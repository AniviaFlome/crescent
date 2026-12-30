{
  fetchurl,
  stdenv,
  autoPatchelfHook,
  python312Packages,
  cudaPackages,
}:
let
  py = python312Packages;
in
py.buildPythonPackage {
  pname = "onnxruntime-gpu";
  version = "1.22.0";
  format = "wheel";

  src = fetchurl {
    url = "https://files.pythonhosted.org/packages/b5/5c/3f9700ba277d52c121dd2cebc8a672fb60b53e888972fc6682b6692a766c/onnxruntime_gpu-1.22.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl";
    hash = "sha256-hrBkyPbL5toD9R9GNRI32YX4/V65B9P5mX6pGIETGhM=";
  };

  nativeBuildInputs = [ autoPatchelfHook ];

  buildInputs = [
    stdenv.cc.cc.lib
    cudaPackages.cuda_cudart
    cudaPackages.libcublas
    cudaPackages.cudnn
    cudaPackages.libcufft
    cudaPackages.libcurand
    cudaPackages.cuda_nvrtc
  ];

  # libcuda.so.1 is provided at runtime by /run/opengl-driver/lib; TensorRT is optional.
  autoPatchelfIgnoreMissingDeps = [
    "libcuda.so.1"
    "libnvinfer.so.*"
    "libnvinfer_plugin.so.*"
    "libnvonnxparser.so.*"
  ];

  dependencies = [
    py.coloredlogs
    py.flatbuffers
    py.numpy
    py.packaging
    py.protobuf
    py.sympy
  ];

  doCheck = false;
  pythonImportsCheck = [ "onnxruntime" ];

  meta = {
    description = "ONNX Runtime with CUDA execution provider (official prebuilt wheel)";
    platforms = [ "x86_64-linux" ];
  };
}
