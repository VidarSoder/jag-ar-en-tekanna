# Make an NVIDIA machine ready to train the cut-out: a venv with the same torch and timm as the
# MacBook Pro (CUDA wheels on Linux), in ~/seemugg-gpu.
#     bash mug-from-photo/training/gpu-box/setup.sh <ssh host>
set -eu
H=$1
ssh -o BatchMode=yes "$H" bash -s <<'REMOTE'
set -eu
export PATH="$PATH:/usr/lib/wsl/lib"   # WSL2 keeps nvidia-smi there
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
command -v rsync > /dev/null || { apt-get update -qq && apt-get install -y -qq rsync > /dev/null; }  # a bare container (vast.ai) has none
mkdir -p ~/seemugg-gpu
# Python 3.12 like the Macs (the training code uses its f-strings), whatever the machine has:
# uv fetches it when the system's is older (a vast.ai PyTorch image has 3.11).
if ! { [ -x ~/seemugg-gpu/venv/bin/python ] && ~/seemugg-gpu/venv/bin/python -c "import sys; sys.exit(sys.version_info < (3, 12))"; }; then
  rm -rf ~/seemugg-gpu/venv
  python3 -m pip install -q uv 2> /dev/null || pip install -q uv
  python3 -m uv venv -q --python 3.12 ~/seemugg-gpu/venv
fi
python3 -m uv pip install -q --python ~/seemugg-gpu/venv/bin/python "torch==2.14.1" "timm==1.0.30" pillow scipy numpy onnx
~/seemugg-gpu/venv/bin/python -c "import sys, torch; print('python', sys.version.split()[0], 'torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"
REMOTE
