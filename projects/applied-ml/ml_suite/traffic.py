"""Train a small single-stage sign detector and run its portable ONNX model."""
import argparse
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image

WIDTH, HEIGHT, STRIDE = 384, 224, 8
CLASSES = ("Restriction", "Warning", "Mandatory", "Other sign")
DEFAULT_MODEL = Path(__file__).resolve().parents[1] / "models" / "traffic.onnx"


def sign_family(label):
    if label in (0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 15, 16):
        return 0
    if label == 11 or 18 <= label <= 31:
        return 1
    if 33 <= label <= 40:
        return 2
    return 3


def prepare(image):
    pixels = np.asarray(image.convert("RGB").resize((WIDTH, HEIGHT)), dtype=np.float32)
    return pixels.transpose(2, 0, 1) / 255


def overlap(box, other):
    left, top = max(box[0], other[0]), max(box[1], other[1])
    right, bottom = min(box[2], other[2]), min(box[3], other[3])
    intersection = max(0, right - left) * max(0, bottom - top)
    area = (box[2] - box[0]) * (box[3] - box[1])
    other_area = (other[2] - other[0]) * (other[3] - other[1])
    return intersection / max(area + other_area - intersection, 1e-8)


def decode(prediction, threshold=0.25):
    """Decode normalized corners and apply class-agnostic non-maximum suppression."""
    prediction = prediction.transpose(1, 2, 0)
    confidence = 1 / (1 + np.exp(-np.clip(prediction[..., 0], -25, 25)))
    cells = np.argwhere(confidence >= threshold)
    cells = sorted(cells, key=lambda cell: confidence[tuple(cell)], reverse=True)[:150]
    result = []
    for y, x in cells:
        values = prediction[y, x]
        size = np.exp(np.clip(values[3:5], -2, 4)) * STRIDE
        center = (np.array([x, y]) + 1 / (1 + np.exp(-np.clip(values[1:3], -25, 25)))) * STRIDE
        corners = np.r_[center - size / 2, center + size / 2] / [WIDTH, HEIGHT, WIDTH, HEIGHT]
        box = np.clip(corners, 0, 1).tolist()
        if any(overlap(box, hit["box"]) > 0.35 for hit in result):
            continue
        label = int(values[5:].argmax())
        result.append({"box": box, "label": CLASSES[label], "class_id": label, "score": float(confidence[y, x])})
    return result


@lru_cache(maxsize=2)
def session(model):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    return ort.InferenceSession(str(model), sess_options=options, providers=["CPUExecutionProvider"])


def detect(image, model=DEFAULT_MODEL, threshold=0.25):
    raw, = session(Path(model)).run(None, {"image": prepare(image)[None]})
    return decode(raw[0], threshold)


def validate_report(report):
    """Check the fields the app reads from traffic.json before serving it."""
    try:
        threshold = float(report["threshold"])
        precision, recall = float(report["test"]["precision"]), float(report["test"]["recall"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Traffic report is missing or has a malformed field: {exc}") from None
    if not (0 < threshold < 1 and 0 <= precision <= 1 and 0 <= recall <= 1):
        raise ValueError("Traffic report threshold and metrics must be between 0 and 1.")
    return report


def load_archive(archive):
    """Read annotated scenes directly from the official archive without unpacking PPMs."""
    import io

    with ZipFile(archive) as handle:
        annotations_path = next(name for name in handle.namelist() if name.endswith("/gt.txt"))
        annotations = {}
        for line in handle.read(annotations_path).decode("ascii").splitlines():
            if not line.strip():
                continue
            name, *fields = line.split(";")
            *box, label = map(int, fields)
            annotations.setdefault(name, []).append((box, sign_family(label)))

        parent = annotations_path.rsplit("/", 1)[0]
        names = sorted(name for name in handle.namelist()
                       if name.startswith(parent + "/") and name.count("/") == parent.count("/") + 1
                       and name.lower().endswith(".ppm"))
        pixels, boxes = [], []
        for name in names:
            with Image.open(io.BytesIO(handle.read(name))) as scene:
                w, h = scene.size
                pixels.append(np.asarray(scene.resize((WIDTH, HEIGHT)).convert("RGB")))
            boxes.append([(np.array(box, dtype=np.float32) / [w, h, w, h], label)
                          for box, label in annotations.get(name.rsplit("/", 1)[-1], [])])
    return np.stack(pixels), boxes


def targets(boxes):
    result = np.zeros((HEIGHT // STRIDE, WIDTH // STRIDE, 6), dtype=np.float32)
    for box, label in boxes:
        left, top, right, bottom = box * [WIDTH, HEIGHT, WIDTH, HEIGHT]
        cx, cy = (left + right) / (2 * STRIDE), (top + bottom) / (2 * STRIDE)
        x, y = int(cx), int(cy)
        if 0 <= x < result.shape[1] and 0 <= y < result.shape[0]:
            result[y, x] = [1, cx - x, cy - y, np.log(max(right-left, 1) / STRIDE),
                            np.log(max(bottom-top, 1) / STRIDE), label]
    return result


def detection_metrics(predictions, boxes, threshold):
    true = false = total = 0
    for image, truth in zip(predictions, boxes, strict=True):
        total += len(truth)
        unmatched = set(range(len(truth)))
        for hit in decode(image, threshold):
            possibilities = [(overlap(hit["box"], truth[j][0]), j) for j in unmatched
                             if hit["class_id"] == truth[j][1]]
            similarity, index = max(possibilities, default=(0, -1))
            if similarity >= 0.5:
                true += 1
                unmatched.remove(index)
            else:
                false += 1
    precision = true / max(true + false, 1)
    recall = true / max(total, 1)
    return {"precision": precision, "recall": recall, "f1": 2 * precision * recall / max(precision + recall, 1e-8),
            "ground_truth_boxes": total, "correct_boxes": true, "false_boxes": false}


def train(archive, output, epochs, threads):
    import json

    import torch
    from torch import nn
    from torch.nn import functional as F

    torch.manual_seed(42)
    torch.set_num_threads(threads)
    rng = np.random.default_rng(42)

    def conv(before, after, stride=1):
        return [nn.Conv2d(before, after, 3, stride, 1, bias=False), nn.BatchNorm2d(after), nn.SiLU()]

    model = nn.Sequential(*conv(3, 16, 2), *conv(16, 24, 2), *conv(24, 32),
                          *conv(32, 48, 2), *conv(48, 48), *conv(48, 64),
                          *conv(64, 64), nn.Conv2d(64, 5 + len(CLASSES), 1))
    with torch.no_grad():
        model[-1].bias[0] = -3
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.002)
    scenes, boxes = load_archive(archive)
    print(f"Read {len(scenes)} road scenes", flush=True)
    groups = rng.permutation((len(scenes) + 9) // 10)
    mask = np.arange(len(scenes)) // 10
    test_ids = np.flatnonzero(np.isin(mask, groups[:14]))
    val_ids = np.flatnonzero(np.isin(mask, groups[14:26]))
    train_ids = np.flatnonzero(np.isin(mask, groups[26:]))
    truth = np.stack([targets(b) for b in boxes])

    def batch(ids):
        return torch.from_numpy(scenes[ids]).permute(0, 3, 1, 2).float().div(255)

    def predictions(ids):
        model.eval()
        with torch.inference_mode():
            return np.concatenate([model(batch(part)).numpy() for part in np.array_split(ids, (len(ids)+11)//12)])

    best = -1
    for epoch in range(epochs):
        model.train()
        running = 0
        for ids in np.array_split(rng.permutation(train_ids), (len(train_ids)+15)//16):
            image, target = batch(ids), torch.from_numpy(truth[ids])
            image = (image * rng.uniform(.81, 1.2) + rng.uniform(-.055, .055)).clamp(0, 1)
            prediction = model(image).permute(0, 2, 3, 1)
            positive = target[..., 0] == 1
            score = prediction[..., 0].sigmoid()
            probability = torch.where(positive, score, 1-score)
            weights = torch.where(positive, 1.0, 0.1)
            binary = F.binary_cross_entropy_with_logits(prediction[..., 0], target[..., 0], reduction="none")
            loss = (weights * (1-probability).square() * binary).sum() / positive.sum().clamp(min=1)
            if positive.any():
                loc = prediction[positive]
                labels = target[positive]
                location = F.l1_loss(torch.cat([loc[:, 1:3].sigmoid(), loc[:, 3:5]], dim=1), labels[:, 1:5])
                loss += 3 * location + F.cross_entropy(loc[:, 5:], labels[:, 5].long())
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            running += float(loss.detach())
        values = predictions(val_ids)
        thresholds = [0.15, 0.25, 0.35, 0.45, 0.55, 0.65]
        validation, threshold = max(
            ((detection_metrics(values, [boxes[i] for i in val_ids], t), t) for t in thresholds),
            key=lambda item: item[0]["f1"],
        )
        print(f"Epoch {epoch+1}/{epochs} loss={running:.2f} validation F1={validation['f1']:.3f}", flush=True)
        if validation["f1"] > best:
            best = validation["f1"]
            best_threshold = threshold
            best_state = {key: tensor.detach().clone() for key, tensor in model.state_dict().items()}

    model.load_state_dict(best_state)
    test = detection_metrics(predictions(test_ids), [boxes[i] for i in test_ids], best_threshold)
    model.eval()
    output.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(model, torch.zeros((1, 3, HEIGHT, WIDTH)), str(output / "traffic.onnx"),
                      input_names=["image"], output_names=["predictions"], opset_version=17, dynamo=False)
    report = {"threshold": best_threshold, "train_scenes": len(train_ids), "validation_scenes": len(val_ids),
              "test_scenes": len(test_ids), "iou": .5, "test": test, "epochs": epochs}
    (output / "traffic.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Official FullIJCNN2013.zip archive")
    parser.add_argument("--output", type=Path, default=DEFAULT_MODEL.parent)
    parser.add_argument("--epochs", type=int, choices=range(1, 101), default=34, metavar="1–100")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    train(args.archive, args.output, args.epochs, args.threads)
