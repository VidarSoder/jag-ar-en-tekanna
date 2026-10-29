# Lending an NVIDIA GPU to SeeKopp: setup guide for a Windows machine

This guide is for the owner of the Windows machine, or for a Claude helping them. Read it through and
explain each step to the owner before running it. Every step needs their OK, because it changes
their machine.

## What this is for

Vidar's project SeeKopp trains a small image model that cuts the cup out of a photo
(MobileNetV3, PyTorch). Vidar's Macs will log in over **Tailscale with ssh** and run the training
on this machine's NVIDIA card. The run takes a few hours and needs about 3 GB of data.

The access granted is:
- **Who:** ssh login with Vidar's two public keys only. No password is shared.
- **From where:** only Tailscale addresses (100.64.0.0/10). Nothing is opened to the internet.
- **What is installed:** Windows' own OpenSSH Server, WSL2 with Ubuntu, and later, inside Ubuntu,
  Python with PyTorch. Nothing runs on startup except the ssh service.
- **How to undo it:** see the end of this guide.

## 1. Check the GPU (no changes)

In PowerShell:

    nvidia-smi

Note the card's name, the driver version and the CUDA version in the top-right corner. An RTX 50
card (e.g. 5070) needs **driver 570 or later**. If the driver is older, update it from NVIDIA or the
NVIDIA app before going on.

## 2. Turn on the ssh server (PowerShell as administrator)

    Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
    Start-Service sshd
    Set-Service -Name sshd -StartupType Automatic
    New-NetFirewallRule -Name sshd-tailscale -DisplayName "OpenSSH via Tailscale only" -Enabled True `
      -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 -RemoteAddress 100.64.0.0/10

If Windows already created a broader rule named `OpenSSH-Server-In-TCP`, the owner may restrict it
too: `Set-NetFirewallRule -Name OpenSSH-Server-In-TCP -RemoteAddress 100.64.0.0/10`.

## 3. Let Vidar's keys in

Find out whether the owner's account is an administrator:

    net localgroup administrators

**If it is** (the usual case), Windows reads keys only from one shared file:

    $keys = @(
      'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIES9r8o+dwpUnb9QJIVt3+KxG/AH2ck+zb1ly3uox3aZ vidar-air',
      'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAINIVA7s+9MQT6vuSND1JZKmhePtOGkS+HceLIca+TdSf vidar-pro'
    )
    Add-Content -Force -Path "$env:ProgramData\ssh\administrators_authorized_keys" -Value $keys
    icacls.exe "$env:ProgramData\ssh\administrators_authorized_keys" /inheritance:r /grant "Administrators:F" /grant "SYSTEM:F"

**If it is not**, the same two lines go in `C:\Users\<user>\.ssh\authorized_keys` instead.

## 4. Ubuntu in WSL2 (PowerShell as administrator)

The training runs in Ubuntu inside Windows. It uses the Windows NVIDIA driver; nothing NVIDIA is
installed in Ubuntu.

    wsl --install -d Ubuntu-24.04

If Windows asks to restart, restart. Then open "Ubuntu" from the Start menu once and create a
Linux user (any name and password). Then, in Ubuntu:

    sudo apt update && sudo apt install -y python3-venv rsync
    nvidia-smi

The last command should show the same card as in step 1.

To keep WSL running while no window is open, create `C:\Users\<user>\.wslconfig` with these two
lines, then run `wsl --shutdown` in PowerShell:

    [wsl2]
    vmIdleTimeout=-1

## 5. While training runs

- Windows must not go to sleep. Either the owner keeps it awake, or (with their OK) runs
  `powercfg /change standby-timeout-ac 0`, and sets it back afterwards, e.g.
  `powercfg /change standby-timeout-ac 30`.
- The GPU will be fully busy. Games or other GPU work will be slow, and will slow the training.

## 6. Report back to Vidar

Send these values:
- the **Windows username** (the folder name under `C:\Users\`) and whether it is an administrator
- the **Linux username** in Ubuntu
- the **GPU name, driver version and CUDA version** from `nvidia-smi`
- whether `nvidia-smi` works **inside Ubuntu**
- the machine's **Tailscale name or address** (e.g. `desktop-rmuenn8`, 100.115.133.57)

## Undoing everything afterwards

    Stop-Service sshd; Set-Service -Name sshd -StartupType Disabled
    Remove-NetFirewallRule -Name sshd-tailscale
    Remove-Item "$env:ProgramData\ssh\administrators_authorized_keys"
    wsl --unregister Ubuntu-24.04

The last command deletes the Ubuntu installation and all training files in it.
