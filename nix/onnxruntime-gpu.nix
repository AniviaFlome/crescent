{
  lib,
  fetchurl,
  stdenv,
  autoPatchelfHook,
  python3Packages,
  cudaPackages,
}:
let
  py = python3Packages;
  pyVersion = lib.versions.majorMinor py.python.version;
  cudaMajor = toString (cudaPackages.cudaMajorVersion or 12);
  wheels = {
    "12-python3.12" = {
      version = "1.22.0";
      url = "https://files.pythonhosted.org/packages/b5/5c/3f9700ba277d52c121dd2cebc8a672fb60b53e888972fc6682b6692a766c/onnxruntime_gpu-1.22.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl";
      hash = "sha256-hrBkyPbL5toD9R9GNRI32YX4/V65B9P5mX6pGIETGhM=";
    };
    "12-python3.13" = {
      version = "1.22.0";
      url = "https://files.pythonhosted.org/packages/ae/26/35efe9dae012f453f2f7698dec3604368ce91ee2a0464336d2284fe02e3b/onnxruntime_gpu-1.22.0-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl";
      hash = "sha256-w+Y1eSkxxe30impEuNr090qUWOLWAkXSTZHim2wceqU=";
    };
    "13-python3.13" = {
      version = "1.32.0";
      url = "https://files.pythonhosted.org/packages/a9/b6/759cc7838e5640d30e365e3b8466987172526faabf1779f0bf776f566b1e/onnxruntime_gpu-1.32.0-cp313-cp313-manylinux_2_28_x86_64.whl";
      hash = "sha256-087HDnp9z7CF4OZFghAhFUGjP/v4nGpuTj1q33JizW0=";
    };
    "13-python3.14" = {
      version = "1.32.0";
      url = "https://files.pythonhosted.org/packages/3f/dd/96aa2326c63667e65282733ce6fa1206389f9f62a62d19187ffb4523b311/onnxruntime_gpu-1.32.0-cp314-cp314-manylinux_2_28_x86_64.whl";
      hash = "sha256-mKTsFt08Oc/wnx/LwR/nzYB02ZU+5so4J9XChHwqkts=";
    };
  };
  wheel =
    wheels."${cudaMajor}-python${pyVersion}"
      or (throw "onnxruntime-gpu: unsupported CUDA ${cudaMajor} / Python ${pyVersion}");
in
py.buildPythonPackage {
  pname = "onnxruntime-gpu";
  inherit (wheel) version;
  format = "wheel";

  src = fetchurl {
    inherit (wheel) url hash;
  };

  nativeBuildInputs = [ autoPatchelfHook ];

  buildInputs = [
    stdenv.cc.cc.lib
    cudaPackages.cuda_cudart
    cudaPackages.libcublas
    cudaPackages.cudnn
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
