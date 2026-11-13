# Training speed trials

Small benchmarks of the teacher's network on Apple GPUs, to find what makes a training step faster without changing
what it learns. The findings and the plan: [../../docs/studio-speed.md](../../docs/studio-speed.md).

```
speed/
├── README.md
└── block-bench.py   one ConvNeXt-Large block's parts (depthwise conv, LayerNorm, MLP, the whole block) and bf16
                     matrix products, forward and backward, at the teacher's shapes, in torch (MPS) or MLX;
                     one JSON line per case (median and fastest repeat, TFLOP/s); small enough to run beside a training
```

On the Studio it runs from `~/Desktop/develop/keyboard-training/trials/` (copied there), torch from `venv/`, MLX from
`venv-mlx/` (MLX 0.32.4 only; the trainer's venv is untouched). Every run goes through `time-tracking/bin/timelog run`.
