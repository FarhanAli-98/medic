# Facial recognition with supervised learning

This project is for a small, opt-in gallery. Add two to six photos for a consenting adult under a label. The application averages the labeled embeddings to create a reference vector for that person. A new photo can match an enrolled person or return “No match.”

![Local enrollment and matching workflow](../ml_suite/static/face-cover.webp)

## Model and flow

[YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) detects a single face and five landmarks. Pre-trained [SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) aligns the crop and generates a 128-dimensional vector. The supervised gallery stores the normalized mean vector for each labeled class. It uses cosine similarity to choose a match only when the score and the gap from the next candidate cross the thresholds.

`Consented photo → detection and alignment → embedding → enrolled class or unknown`

## Run and verify

Open `/face` on the local server, enroll with distinct photos of the same consenting participant, and compare a fresh photo. If several people have enrolled, try both an enrolled participant and one who agreed to a check without enrollment. Delete the profile when finished.

Photos are processed in memory. SQLite stores display names, photo counts, and derived embeddings locally. A face embedding is biometric data. The app has a local delete action and intentionally binds to the loopback address. The shipped ONNX weights are the pretrained encoder and detector. The user supplies the supervised identity labels at runtime and starts with an empty gallery.

See [source](../ml_suite/face.py), [YuNet weights and MIT license](../models/YuNet-LICENSE.txt), and [SFace weights and Apache 2.0 license](../models/SFace-LICENSE.txt). The application uses fixed thresholds for similarity and the gap between the two closest matches. The functional check covers enrollment, matching, unknown rejection in the scorer, and deletion. A population-level accuracy or security claim would require a separate consented evaluation.
