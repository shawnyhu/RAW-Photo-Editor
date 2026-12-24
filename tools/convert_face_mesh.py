# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a static CPU ONNX (NCHW) for the two needed outputs of MediaPipe Face Mesh V2.

Rebuild with Python 3.13, tflite 2.18.0, numpy 2.5.5 and onnx 1.24.0:
    python convert_face_mesh.py face_landmarker.task face_mesh.onnx
"""
import hashlib
import sys
import zipfile

import numpy as np
import onnx
from onnx import helper, numpy_helper
import tflite as tf


def convert(bundle, path):
    with zipfile.ZipFile(bundle) as archive:
        source = archive.read('face_landmarks_detector.tflite')
    if hashlib.sha256(source).hexdigest() != 'c7d54204ce0448474c7f3fa9af494787c0965cbdd6f20fc72867e43046bd43d5':
        raise ValueError('Expected the MediaPipe Face Landmarker float16/1 face mesh')
    model = tf.Model.GetRootAsModel(source, 0)
    graph = model.Subgraphs(0)
    nodes, constants, weights = [], {}, {}
    points, score = graph.Outputs(0), graph.Outputs(1)

    def buffer(i, dtype):
        t = graph.Tensors(i)
        return model.Buffers(t.Buffer()).DataAsNumpy().view(dtype).reshape(t.ShapeAsNumpy())

    def value(i):
        return helper.make_tensor_value_info(str(i), onnx.TensorProto.FLOAT,
                                             graph.Tensors(i).ShapeAsNumpy()[[0, 3, 1, 2]].tolist())

    for index in range(graph.OperatorsLength()):
        op = graph.Operators(index)
        k = model.OperatorCodes(op.OpcodeIndex()).BuiltinCode()
        args = op.InputsAsNumpy().tolist()
        out = op.Outputs(0)
        if k == tf.BuiltinOperator.DEQUANTIZE:
            weights[out] = buffer(args[0], '<f2').astype('f')
            continue
        if out > points or out == 471:  # skip unused tongue-out branch
            continue
        attrs = {}
        if k in (tf.BuiltinOperator.CONV_2D, tf.BuiltinOperator.DEPTHWISE_CONV_2D,
                 tf.BuiltinOperator.MAX_POOL_2D):
            depthwise = k == tf.BuiltinOperator.DEPTHWISE_CONV_2D
            if k == tf.BuiltinOperator.MAX_POOL_2D:
                kind, opt = 'MaxPool', tf.Pool2DOptions()
            else:
                kind = 'Conv'
                opt = tf.DepthwiseConv2DOptions() if depthwise else tf.Conv2DOptions()
                kernel = weights[args[1]]
                if depthwise:
                    attrs['group'] = kernel.shape[-1]
                constants[args[1]] = kernel.transpose((3, 0, 1, 2) if depthwise else (0, 3, 1, 2))
                constants[args[2]] = weights[args[2]]
            opt.Init(op.BuiltinOptions().Bytes, op.BuiltinOptions().Pos)
            assert opt.FusedActivationFunction() == tf.ActivationFunctionType.NONE
            attrs['strides'] = [opt.StrideH(), opt.StrideW()]
            if opt.Padding() == tf.Padding.SAME:
                attrs['auto_pad'] = 'SAME_UPPER'
            if kind == 'MaxPool':
                attrs['kernel_shape'] = [opt.FilterHeight(), opt.FilterWidth()]
        elif k == tf.BuiltinOperator.ADD:
            kind = 'Add'
        elif k == tf.BuiltinOperator.PAD:
            kind = 'Pad'
            constants[args[1]] = buffer(args[1], '<i4')[[0, 3, 1, 2]].T.flatten().astype('int64')
        elif k == tf.BuiltinOperator.PRELU:
            kind = 'PRelu'
            constants[args[1]] = weights[args[1]].reshape(-1, 1, 1)
        else:
            raise ValueError(f'Unsupported operator {k}')
        nodes.append(helper.make_node(kind, list(map(str, args)), [str(out)], **attrs))
    net = helper.make_graph(nodes, 'MediaPipe Face Mesh V2', [value(graph.Inputs(0))],
                            [value(points), value(score)],
                            [numpy_helper.from_array(a, str(i)) for i, a in constants.items()])
    output = helper.make_model(net, opset_imports=[helper.make_opsetid('', 13)], ir_version=8)
    output.doc_string = 'Google MediaPipe Face Mesh V2. Modified to NCHW ONNX FP32 without the tongue-out head. Apache-2.0.'
    onnx.checker.check_model(output)
    onnx.save(output, path)


if __name__ == '__main__':
    convert(*sys.argv[1:])
