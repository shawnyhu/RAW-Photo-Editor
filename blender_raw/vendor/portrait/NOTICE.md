# Retouch portrait models

Retouch runs these models on the local CPU with [ONNX Runtime](../THIRD_PARTY.md#retouch). The models locate faces, estimate landmark positions and segment skin. They do not determine a person's identity.

## YuNet face detection

Copyright (c) 2020 Shiqi Yu. [MIT License](LICENSE.YuNet).

The [OpenCV Zoo YuNet model](https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet) is distributed unchanged. The dynamic image dimensions allow detection at two scales. Retouch uses the eye positions to align the face crops for landmark estimation.

| File | SHA-256 |
|---|---|
| [face_detection_yunet_2026may.onnx](https://media.githubusercontent.com/media/opencv/opencv_zoo/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/face_detection_yunet_2026may.onnx) | `ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0` |

## MediaPipe Face Mesh V2

Google [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker), [Apache License 2.0](APACHE.txt). The [model card](https://huggingface.co/litert-community/MediaPipe-FaceLandmarker/blob/cfb66f449dc5cb9f8dada3d52174d4cdae1c9ef1/README.md) identifies the original bundle.

RAW Photo Editor converted the landmark detector to ONNX opset 13, with channel-first FP32 tensors and a fixed batch size of one. The modified model retains the 478 landmarks and face presence score and omits the tongue-out branch. The [Face Mesh connections](https://github.com/google-ai-edge/mediapipe/blob/e9957c0b93ea2f98182e7d885eef74f4cd03fd91/mediapipe/python/solutions/face_mesh_connections.py), copyright 2021 The MediaPipe Authors, are licensed under Apache 2.0. Retouch reorders the contours into closed polygons and adds nostril boundaries.

| File | SHA-256 |
|---|---|
| [Original face_landmarker.task, float16 v1](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` |
| `face_landmarks_detector.tflite` in the bundle | `c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5` |
| Included `face_mesh.onnx` | `745935d0686a5772a856382bcabfe4c591b8a38ebc459e7b5e8ae3e00ba44642` |

To reproduce the conversion from the source checkout, use Python 3.13 with tflite 2.18.0, NumPy 2.5.5 and ONNX 1.24.0.

```sh
python tools/convert_face_mesh.py face_landmarker.task face_mesh.onnx
```

## MediaPipe Selfie Multiclass

Adel Ahmadyan, Google, May 10, 2023. [Apache License 2.0](APACHE.txt). See the [Image Segmenter documentation](https://ai.google.dev/edge/mediapipe/solutions/vision/image_segmenter#multiclass-model) and [model card](https://huggingface.co/litert-community/MediaPipe-ImageSegmenter-Selfie-Multiclass/resolve/main/Model%20Card%20Multiclass%20Segmentation.pdf).

RAW Photo Editor converted the 256 × 256 model to ONNX opset 17, retaining the learned weights. The conversion normalizes tensor names, represents nearest-neighbor upsampling with equivalent integer floor sampling and adds a six-way softmax. The output classes are background, hair, body skin, face skin, clothes and other.

| File | SHA-256 |
|---|---|
| [Original selfie_multiclass_256x256.tflite, float32 v1](https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite) | `c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0` |
| Included `selfie.onnx` | `c125eedc1cddb964dc9d871e057f4bd81bc9c5410fc390e0cfffddd194a7ff35` |

To reproduce the conversion from the source checkout, use Python 3.12.14 with tensorflow-cpu 2.22.0, tf2onnx 1.17.0, NumPy 2.5.5 and ONNX 1.24.0.

```sh
PYTHONHASHSEED=0 TF_ENABLE_ONEDNN_OPTS=0 python tools/convert_selfie.py selfie_multiclass_256x256.tflite selfie.onnx
```
