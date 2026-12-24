# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a MediaPipe Selfie Multiclass v1 ONNX with normalized RGB input and class probabilities.
Python 3.12: pip install tensorflow-cpu==2.22.0 tf2onnx==1.17.0 onnx==1.24.0 numpy==2.5.5
PYTHONHASHSEED=0 python convert_selfie.py selfie.tflite selfie.onnx
"""
import hashlib
from pathlib import Path
import sys

import onnx
from onnx import helper

# https://storage.googleapis.com/mediapipe-models/image_segmenter/selfie_multiclass_256x256/float32/1/selfie_multiclass_256x256.tflite
SOURCE_SHA = 'c6748b1253a99067ef71f7e26ca71096cd449baefa8f101900ea23016507e0e0'


def convert(source, output):
    import tf2onnx
    if hashlib.sha256(Path(source).read_bytes()).hexdigest() != SOURCE_SHA:
        raise ValueError('Expected the MediaPipe Selfie Multiclass 256x256 float32 v1 model')
    model, _ = tf2onnx.convert.from_tflite(source, opset=17)
    finalize(model, output)


def finalize(model, output):
    graph = model.graph
    # Raw TFLite logits need the same six-way softmax as MediaPipe ImageSegmenter.
    original = graph.input[0].name
    graph.input[0].name = 'image'
    for node in graph.node:
        # Every nearest resize in v1 is 2x with floor. For integer x,
        # floor((x + 0.5)/2) == floor(x/2). Avoid the deprecated TF attribute.
        if node.op_type == 'Resize':
            for attr in node.attribute:
                if attr.name == 'coordinate_transformation_mode' and attr.s == b'tf_half_pixel_for_nn':
                    attr.s = b'asymmetric'
        for i, tensor in enumerate(node.input):
            if tensor == original:
                node.input[i] = 'image'
    graph.node.append(helper.make_node('Softmax', [graph.output[0].name], ['probabilities'], axis=-1))
    graph.output[0].name = 'probabilities'
    graph.name = 'MediaPipe Selfie Multiclass'
    graph.doc_string = ('Google MediaPipe Selfie Multiclass v1, Apache-2.0. Converted to ONNX with softmax. '
                        'Input RGB [-1,1]. Channels: background, hair, body-skin, face-skin, clothes, others.')
    canonicalize(graph)
    onnx.checker.check_model(model)
    onnx.save(model, output)
    print(hashlib.sha256(Path(output).read_bytes()).hexdigest(), output)


def canonicalize(graph):
    # tf2onnx generates process-specific names and initializer order.
    names = {'image': 'image', 'probabilities': 'probabilities', '': ''}
    for index, node in enumerate(graph.node):
        node.name = f'{node.op_type}_{index}'
        for tensors in (node.input, node.output):
            for i, tensor in enumerate(tensors):
                tensors[i] = names.setdefault(tensor, f't{len(names)}')
    for item in graph.initializer:
        item.name = names[item.name]
    graph.initializer.sort(key=lambda t: t.name)


if __name__ == '__main__':
    convert(*sys.argv[1:])
