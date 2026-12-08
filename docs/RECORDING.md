# Recording the NVIDIA driver on your card

A recording shows what NVIDIA's own driver (390.157, the last one for Fermi) does to your card when it changes
performance levels: which registers, in which order, with which waits. It is the kernel's built-in `mmiotrace` — no
NVIDIA code is read or disassembled, only the driver's traffic to the hardware is logged. For a card that misbehaves
with the lab build, or whose memory we cannot switch yet, a recording helps more than anything else we can ask for.

It takes one evening. Nothing is changed on your everyday system: the recording runs from a separate small Linux
installed on a USB stick (or a spare disk or partition).

Why a separate system: NVIDIA 390 does not build on current kernels, and the recording needs a quiet system where
nothing else touches the card. Ubuntu Server 22.04 with its original 5.15 kernel is the one combination we have used
on every recording so far, including a laptop with two graphics adapters (issue 6).

## What you need

- a USB stick or disk of 16 GB or more that may be erased;
- a second USB stick for the Ubuntu installer (or any other way to start it);
- a wired network connection is the easiest for the installation.

## 1. Install Ubuntu Server 22.04 on the stick

1. Download **Ubuntu Server 22.04 LTS** (not Desktop: Desktop installs a newer kernel on which NVIDIA 390 does not
   build) and start the installer.
2. As the installation target choose **the stick**, the whole device. Check the size and model twice.
   **The boot loader must go to the stick too, not to your internal disk.** The safest way, if you can: disconnect or
   disable the internal disk for the time of the installation.
3. Minimal installation, no extra snaps, user name of your choice. You do not need a desktop.
4. Boot from the stick (the firmware boot menu: F12, F8 or Esc on most machines; Esc on ASUS laptops).

Check the kernel: `uname -r` must print `5.15.0-…`.

## 2. Install the driver and the tools

```
sudo apt update
sudo apt install -y nvidia-driver-390 nvidia-settings xserver-xorg-core xserver-xorg-input-libinput xinit xterm \
     x11-xserver-utils mesa-utils python3 git xz-utils
git clone https://github.com/xnderv/nouveau-fix.git
```

The recording script loads the NVIDIA driver itself, twice, so the driver must **not** load at boot:

```
printf 'blacklist nvidia\nblacklist nvidia_drm\nblacklist nvidia_modeset\nblacklist nouveau\noptions nouveau modeset=0\n' | sudo tee /etc/modprobe.d/trace-lab.conf
sudo update-initramfs -u
```

X configuration, `/etc/X11/xorg.conf`:

```
Section "Device"
    Identifier "nv"
    Driver     "nvidia"
    BusID      "PCI:1:0:0"
    Option     "Coolbits" "8"
    Option     "AllowEmptyInitialConfiguration" "true"
EndSection
```

`BusID` is your NVIDIA device as `lspci` shows it (`01:00.0` → `PCI:1:0:0`). `AllowEmptyInitialConfiguration` lets X
start on an adapter with no screen attached — needed on laptops where the panel is wired to the Intel adapter.

Reboot (still from the stick). After the reboot `lsmod | grep -E "nvidia|nouveau"` must print nothing.

## 3. Record

On the text console of the stick system, not over ssh and with no desktop running:

```
cd nouveau-fix/trace
sudo bash run-trace.sh
```

About 9 minutes. Do not touch the machine. The script runs the same scenario twice: a control pass without recording,
then the driver is unloaded and everything repeats under mmiotrace (the other CPU cores are switched off for that
time — this is normal). The scenario makes the driver go down under light load, up under heavy load, and through
several sharp transitions.

- The script's messages are in Russian. The line that matters is the last one: `ГОТОВО. Результат: …/out-…` = done,
  with the result directory. A line starting with `СТОП` = it stopped and says why; send us that line.
- **Laptops with two adapters:** the built-in panel will show the text console or stay black during the passes,
  because X runs on the NVIDIA adapter, which has no panel. That is expected; just wait for the last line.
- A blinking Scroll Lock LED (if your keyboard has one) means the system is alive.
- Watchdog: if the NVIDIA driver reports that the card fell off the bus, or nothing moves for two minutes, the script
  saves the logs and **powers the machine off**. Then simply switch it on again and send us what is in the newest
  `out-…` directory.

## 4. Send

Pack the result directory and send it by e-mail (address in the README) or as a link — not to an issue, the directory
contains a snapshot of registers of your card:

```
tar -cf recording.tar out-*/
```

It is a few megabytes to a few hundred, mostly `mmiotrace.txt.xz`. Add your VBIOS image if we do not have it yet
(`tools/card-report.sh` saves it).

## 5. Back to your system

Shut down, pull the stick, boot as usual. Nothing was changed on your everyday system. Keep the stick if you can: a
second recording after a finding takes ten minutes.

## If something does not work

- `uname -r` is not 5.15: you have the Desktop image or the HWE kernel; install `linux-image-generic` and boot it.
- `nvidia-driver-390` does not build: send the tail of `/var/lib/dkms/nvidia/390.157/build/make.log`.
- X does not start: send `/var/log/Xorg.0.log` and the `out-…` directory as they are — the control pass output tells us why.
