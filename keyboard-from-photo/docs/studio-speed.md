# Training speed on the Mac Studio

How to make the teacher's training on the Mac Studio (M5 Ultra, 64-core GPU, 256 GB, macOS 27.2.1, torch 2.14.1)
as fast as it can be, within the owner's budget beside Darkbloom (about 107 GB, a GPU cap of 86 GB, about 8 loaders;
Darkbloom is never stopped). Research and small trials of 2026-11-12; nothing in the trainer has changed yet.

## Where a step's time goes

- **The GPU is the limit, not memory or data.** During t7 (step 5,300) the GPU was 98-100 % busy (`ioreg` Device
  Utilization, ten samples a second apart). Darkbloom's sandbox VMs share it. The trainer used 14 % of one core,
  each loader about 7 %.
- **More memory does not make a step faster by itself.** It only helps by letting the recompute go
  (`--checkpointing` runs every backbone block forward twice) or by a larger batch, which gains nothing per photo
  once the GPU is full.
- **t7's speed:** 2.87-2.92 s a step (75 % scene steps of 32 photos at 512 px, 25 % key steps of 16 at 1024 px,
  bfloat16 autocast, checkpointing, 4 loaders a batch).

## What the sources say

Primary sources first: the code that runs, then Apple.

- **PyTorch's matrix products use the M5's neural accelerators through Apple's MPSGraph.**
  - In torch 2.14.1, `mm`/`addmm`/`linear` go to MPSGraph's `matrixMultiplication` for float and bf16. torch's own
    Metal kernels are used only for odd strides, integers, or with `PYTORCH_MPS_PREFER_METAL` (`use_metal_mm` in
    [LinearAlgebra.mm](https://github.com/pytorch/pytorch/blob/v2.14.1/aten/src/ATen/native/mps/operations/LinearAlgebra.mm)).
  - On M5 (Apple10), bf16 products of more than 2 dimensions are flattened to 2D, a fix for non-deterministic results
    ([Linear.mm](https://github.com/pytorch/pytorch/blob/v2.14.1/aten/src/ATen/native/mps/operations/Linear.mm),
    [pytorch#180776](https://github.com/pytorch/pytorch/issues/180776)).
  - Apple says MPS, MPSGraph and Core ML are accelerated on the M5 without changes, and that the neural accelerators
    speed up matrix multiplication and convolution in fp16, bf16 and int8. Custom kernels reach them only through
    Metal 4 TensorOps or Metal Performance Primitives
    ([Apple tech talk 111432](https://developer.apple.com/videos/play/tech-talks/111432/)). The talk says nothing
    about backward passes.
- **The depthwise convolution has a fast path only in NCHW.**
  - torch's 7x7 depthwise conv goes to MPSGraph's `depthwiseConvolution3D`, but only when the input is not
    channels-last (`isDepthwiseConv = ... && !is_channels_last` in
    [Convolution.mm](https://github.com/pytorch/pytorch/blob/v2.14.1/aten/src/ATen/native/mps/operations/Convolution.mm)).
    Channels-last sends it to the general grouped convolution. That explains why `--channels-last` was 54 % slower
    in the 2026-11-05 trials.
  - torch's own neural-accelerator conv kernels (`conv3d_mpp`, macOS 26.2+) are for 3D convolutions.
- **MLX:**
  - In MLX 0.32.4 (2026-10-14) the neural accelerators (`*_nax` kernels) serve matrix products, attention and
    quantized products. Its convolutions, a dedicated depthwise kernel among them, have no such path
    ([mlx conv.cpp](https://github.com/ml-explore/mlx/blob/v0.32.4/mlx/backend/metal/conv.cpp)).
  - MLX's own tracker has its bf16 matmul 9-18 % slower than PyTorch's on an M5
    ([mlx#3196](https://github.com/ml-explore/mlx/issues/3196)).
- **Already tried here (2026-11-05, `trials/` on the Studio):**
  - fused AdamW: 3.49 against 3.39 s, no gain;
  - torch 2.15.0: 66 % slower;
  - `torch.compile`: 47 % slower, as it recompiles between the 512 and 1024 px batches;
  - channels-last: slower.

## Small trials, 2026-11-12

`training/speed/block-bench.py` times the parts of one ConvNeXt-Large block, forward and backward, at the teacher's
shapes, in torch 2.14.1 and MLX 0.32.4. MLX ran in its own venv on the Studio (`keyboard-training/venv-mlx`). Each run
used at most 12 GB and lasted 1-2 minutes, beside t7. t7 kept its 2.92 s a step.

Beside t7, a case's time varies up to 2x between rounds, so only the fastest of several repeats is used, and
whole-block ratios are not settled. The results are in `keyboard-training/trials/block-bench-1112-*.jsonl`.

Summed over the 36 blocks (stage depths 3, 3, 27, 3), forward + backward, in ms, fastest repeat:

| batch 32 at 512 px | whole blocks | depthwise conv | LayerNorm | MLP |
|---|---|---|---|---|
| torch (fp32 weights, bf16 autocast: as the trainer) | 1674 | 460 | 465 (253 on a contiguous tensor) | 616 |
| torch, bf16 weights | 1617 | 362 | 185 (120 contiguous) | 493 |
| MLX (bf16) | 1276 | 386 | 65 | 876 |
| MLX, `mx.compile` | 990 | 324 | 49 | 617 |

What holds in every round:

1. **torch's matrix products are the fastest:** 83-93 TFLOP/s in bf16 at 4096x4096x4096 beside t7 (MLX 68-84).
   The neural accelerators are in use.
2. **torch's own Metal matmul kernels are about 30x slower** (2.5-3 TFLOP/s): never set `PYTORCH_MPS_PREFER_METAL`.
3. **torch's LayerNorm takes about 28 % of the block time**, against MLX's in about a seventh of the time.
   - About half of it is the permute: timm's block normalizes `x.permute(0, 2, 3, 1)`, which is not contiguous.
   - About half is autocast running LayerNorm in fp32.
   - This is the clearest target.
4. **The depthwise convolution and the MLP cost about the same in both** (compiled MLX).

Whole blocks: compiled MLX's best is 1.7x torch's, but its median over the rounds is no faster (1,916 against 1,753 ms).
Not settled beside t7.

### With the GPU quiet (2026-11-12, 23:41)

No trainer running, Darkbloom as always; three rounds, batch 32 at 512 px, the fastest repeat and the median within
1 % of each other (`trials/block-bench-quiet-1112-2341.jsonl`). Summed over the 36 blocks, forward + backward, ms:

| | whole blocks | depthwise conv | LayerNorm | MLP |
|---|---|---|---|---|
| torch, as the trainer (fp32 weights, autocast) | 1165 | 318 | 172 | 468 |
| torch, LayerNorm in bf16 (`--ln-bf16`) | 1068 | 318 | (199 alone) | 468 |
| torch, bf16 weights | 1036 | 296 | 143 | 444 |
| MLX, `mx.compile` | 759 | 239 | 43 | 513 |

- **The bf16 LayerNorm makes the blocks 8 % faster**, and changes nothing that matters: the forward output is the same
  as autocast's (its fp32 LayerNorm output is rounded to bf16 at the next Linear anyway), and against plain fp32 the
  input's gradient errs by 1.14e-3 instead of 1.10e-3, the weights' by 5.3e-3 as before (`--ln-error`, every stage).
- **Compiled MLX is 1.53x the trainer's way on whole blocks**, 1.42x torch with the bf16 LayerNorm: just over the 1.5x
  bar against today's trainer, under it against the cheap fix. Blocks are not the whole step (stem, heads, losses,
  optimizer, the 1024 px key batches), so a port would gain less. MLX's MLP is slower (513 against 468: its matmul,
  as mlx#3196 says); its gain is in the LayerNorm and the elementwise work `mx.compile` fuses.
- torch's bf16 matmul at 4096³: 92-93 TFLOP/s, MLX 87-90.

## The plan, most certain first

1. **Freeze the stem and the first two stages, and drop the recompute** (`--freeze-stages 2`, no `--checkpointing`).
   - Both switches exist already.
   - Measured 2026-11-05: freezing alone is 22 % faster. With it, batch 32 + 16 without recompute peaked at 84 GB,
     under the 86 GB cap, at 2.27 s a step, against 3.35 s for the same mix with recompute: about 1.45x.
   - Those stages hold 2.5 % of the weights (Detectron2 freezes as much by default).
   - t8 must show on gold that nothing is lost. The memory guard stays on (84 of 86 GB).
2. **A faster LayerNorm in the backbone**, the 28 % above:
   - a. The cheap try: run it in bf16 inside autocast (the weights cast once a step), checked against fp32 for the
     same outputs.
   - b. A Metal kernel (`torch.mps.compile_shader`, an autograd Function) that normalizes over the channels of the
     NCHW tensor in place of permute + LayerNorm, forward and backward, its statistics in fp32.
   - Either is timed with block-bench first, then 150 training steps.
   - 2a measured with the GPU quiet: 8 % on the blocks, the same outputs (above).
   - 2a in the trainer (2026-11-13): `train-reader.py --ln-bf16` swaps each ConvNeXt block's LayerNorm for one in
     bf16 (`model.bf16_layernorms`; the stem's and downsamples' LayerNorm2d stay), the weights' names unchanged, plain
     LayerNorm outside autocast (scoring). On the 5070 (ConvNeXt-Small with the key head, 256 px): output and gradients
     off fp32 by 0.40 % and 0.74 %, as autocast's own; 60 training steps the same losses. On in reader-studio.sh from t9;
     t9's step time against t8's 2.04 s is the measure.
3. **The same benchmark with the GPU quiet**: done 2026-11-12. Compiled MLX is 1.53x today's trainer on whole blocks
   and 1.42x torch with the bf16 LayerNorm, so no port for now: steps 1-2 first, then a whole training step timed in
   both before any port is weighed again.
   - A port of the trainer to MLX (backbone, heads, samplers, checkpoints, the pretrained DINOv3 weights) takes
     days, and is planned only if compiled MLX is at least 1.5x faster on whole blocks.
   - Steps 1-2 come first, since they keep the trainer as it is.
4. **torch nightly in a separate venv**, the same benchmark: kept only if faster at our shapes. The trainer's venv
   stays at 2.14.1.
5. **Less work for the same learning:** key steps at 768 px for the first part of a run and 1024 px at the end
   (progressive resizing), and fewer, better-chosen steps. These change what the model learns, so each is judged on
   gold like any change of recipe.

Darkbloom's share of the GPU stays as it is: it is the owner's, and the plan works around it.

## Memory sizes: one knob (2026-11-13)

The owner: make it easy to choose a bigger, faster run or a slower one that takes less GPU and RAM. Three changes:

- **`train-reader.py --accum N`**: each step's 32 + 16 photos drawn in N parts, their gradients added before the
  update. ConvNeXt has no batch statistics, so the parts add up to the whole: the same learning, the same learning
  rate and steps, in about 1/N of the activations (they are most of the GPU's 84 GB). Tried on the 5070 (MobileNetV3
  at 384 px, 60 steps): the same losses with N = 1, 2 and 4.
- **`--shared-rows`** (on by default): macOS spawns every data worker, and each unpickled its own copy of every set's
  rows (t8's 8 workers: 1.7-5 GB each). `row_store.py` writes the rows once to a mapped file the workers share. Tried
  on the 5070 with spawned workers (6, about 135,000 rows): 2.7 GB in all against 3.8 GB (PSS), the first steps no
  longer waiting for the copies; the Studio's sets are 5-10x bigger.
- **`reader-studio.sh MEM=large|medium|small|tiny`** sets the parts, loaders, GPU cap, recompute and the memory
  guard's resume threshold together:

  | MEM | --accum | loaders | GPU cap | recompute | expected |
  |---|---|---|---|---|---|
  | large | 1 | 4 + 4 | 0.36 (86 GB) | no | t8: 2.04 s a step, about 117 GB before the shared rows |
  | medium | 2 | 4 + 4 | 0.24 (58 GB) | no | measured (t9's last 1,500 steps, 2026-11-14): 2.00 s a step, as fast as large; never out of memory |
  | small | 4 | 3 + 3 | 0.15 (36 GB) | no | slower again, about 45-55 GB |
  | tiny | 4 | 2 + 2 | 0.12 (29 GB) | yes (1.45x) | the least memory |

  t9 at large ran out of MPS memory four times in 12,000 steps (77 GB allocated of the 86 GB cap); medium is as fast
  and is reader-studio.sh's default from t10. The caps below medium are estimates: the first run of each size shows its peak in the guard's log, and a cap too
  low ends the run with an MPS out-of-memory error, never swap. Then the table gets the measured numbers.

