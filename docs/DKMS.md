# Optional DKMS installation

Choose this if you want DKMS to track the tester module and rebuild it on kernel updates.
For a single kernel, the [manual installer](TESTING-core.md#build-and-install) is simpler.
Both use the same patches and clock settings.

**A freeze is still possible.** Keep a [way to reach a shell](boot-recovery.md).
DKMS can install on more than one kernel. It cannot undo a hang automatically.

## Install

Start with the [prerequisites and card check](TESTING-core.md#before-you-start).
Install your distribution’s DKMS and matching headers. Use a kernel with Nouveau as a module.
Remove any manual tester build first. Do not mix installers or use `--force`.

From the repository root, run

```bash
bash lab/dkms-install.sh install
```

The installer stages a versioned snapshot in `/usr/src`, then calls `dkms add` and
`dkms install`. Save the removal command it prints. Check for `installed` on your kernel.
[Refresh the boot image](#refresh-the-boot-image), reboot and
[verify the running driver](TESTING-core.md#check-that-it-runs). Follow your
distribution’s module-signing instructions if Secure Boot rejects it.

On kernel updates, DKMS hooks rebuild the registered snapshot for the new headers.
When full sources are missing, the build downloads the matching upstream Nouveau
sources from GitHub. This needs network access during the update. A distribution
backport or an unavailable release can break the build. Check `dkms status -m nouveau-fix`
before rebooting. For a build failure, save the `make.log` named by DKMS and
remove the registration below. The manual installer also accepts `SRC=/path/to/linux`.

## Remove or update

You can undo this without the checkout. Run `dkms status -m nouveau-fix` and note
the version and affected kernels. Replace `VERSION` with the exact value after
`nouveau-fix/`, or use the command saved at installation.

```bash
sudo dkms remove nouveau-fix/VERSION --all
dkms status -m nouveau-fix
modinfo -n nouveau
```

The registration should be gone. DKMS can archive the stock module during installation
and restore it on removal. Check `modinfo -k KERNEL -n nouveau` for each affected kernel.
Expect the distribution’s path under `kernel/drivers/gpu/drm/nouveau/`. If it is missing,
restore the distribution’s kernel modules package first. Remove any lab boot options,
refresh the affected boot images and reboot. The inactive source copy in `/usr/src` can stay.

To test a newer project revision, remove the old registration, update the checkout
and install again. A kernel update never pulls new patches from this project.

## Refresh the boot image

Use your distribution’s tool after installation and removal. For kernels other
than the running one, substitute the exact kernel release for `"$(uname -r)"`.

| Tool | Command |
|---|---|
| initramfs-tools | `sudo update-initramfs -u -k "$(uname -r)"` |
| dracut | `sudo dracut -f --kver "$(uname -r)"` |
| mkinitcpio | `sudo mkinitcpio -P` (all presets) |

Resolve any errors before rebooting.
