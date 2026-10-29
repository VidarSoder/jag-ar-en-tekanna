# Make an NVIDIA machine ready to train the cut-out: a venv with the same torch and timm as the
# MacBook Pro (CUDA wheels on Linux), in ~/seemugg-gpu.
#     bash mug-from-photo/training/gpu-box/setup.sh <ssh host>
set -eu
H=$1
ssh -o BatchMode=yes "$H" bash -s <<'REMOTE'
set -eu
export PATH="$PATH:/usr/lib/wsl/lib"   # WSL2 keeps nvidia-smi there
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
mkdir -p ~/seemugg-gpu
[ -d ~/seemugg-gpu/venv ] || python3 -m venv ~/seemugg-gpu/venv
~/seemugg-gpu/venv/bin/pip install -q --upgrade pip
~/seemugg-gpu/venv/bin/pip install -q "torch==2.14.1" "timm==1.0.30" pillow scipy numpy
~/seemugg-gpu/venv/bin/python -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"
REMOTE
