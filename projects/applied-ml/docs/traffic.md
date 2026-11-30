# Detect traffic signs with deep learning

Upload a full road image to see where the network located a sign, its family, and its detection score. The detector supports four families: restriction, warning, mandatory, and other signs.

![Model detections on a GTSDB benchmark road image](../ml_suite/static/traffic-cover.webp)

## Data and flow

The [German Traffic Sign Detection Benchmark](https://benchmark.ini.rub.de/gtsdb_dataset.html) includes 900 road scenes with labeled boxes. The convolutional model learns objectness, bounding box offsets, and the sign family on a spatial grid. Inference resizes an input to 384×224 and uses non-maximum suppression to remove duplicate boxes.

`Road photo → CNN grid output → normalized boxes → non-maximum suppression → annotated photo`

Consecutive images are kept in ten-image blocks when splitting into train, validation, and test subsets. Validation selects the checkpoint and confidence threshold. On the held-out scenes, precision was 41.4% and recall was 30.1%. The held-out test counts a detection as correct when the family matches and the intersection over union is at least 0.5. This fixed-size model can miss small, distant, or blurry signs. The image above shows a successful detection on a held-out scene.

## Run and reproduce

Open `/traffic`, run the benchmark scene, or upload a JPG, PNG, or WebP. Download the official [GTSDB archive](https://sid.erda.dk/public/archives/ff17dc924eba88d5d01a807357d6614c/published-archive.html) to retrain.

```sh
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements-train.txt
python -m ml_suite.traffic /path/to/FullIJCNN2013.zip --epochs 34
```

The archive is about 1.6 GB and is read directly without expanding its PPM files to disk. See the [CNN and ONNX inference](../ml_suite/traffic.py), the [exported model](../models/traffic.onnx), and the [measured test results](../models/traffic.json).

The benchmark is from Houben, Stallkamp, Salmen, Schlipsing, and Igel, *Detection of Traffic Signs in Real-World Images: The German Traffic Sign Detection Benchmark*, IJCNN 2013. The included road image comes from the benchmark archive. The model generated the overlay for image analysis and research.
