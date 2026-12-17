# Nouveau patches sent upstream

17 December 2026 · [Reclocking prototype](../README.md) · [Nouveau discussion](https://www.mail-archive.com/nouveau@lists.freedesktop.org/msg55087.html)

Five independent fixes are on the mailing lists. Patchwork lists all five as **New**.
The three experimental reclocking patches have not been submitted for merging.

| Patch | Change | Sent in 2026 | Patchwork | Linux commit / first release |
|---|---|---|---|---|
| [ABI16 v2](v2-0001-drm-nouveau-idle-channel-before-engobj-dtor.patch) | Wait for channel work before destroying an engine object | [23 Oct](https://lore.kernel.org/nouveau/20261023152332.9420-2-xnderv@yandex.com/) | [176773](https://patchwork.freedesktop.org/series/176773/) | — |
| [PWM v3 1/2](v3-0001-drm-nouveau-therm-nv50-mask-pwm-update-bit.patch) | Mask the update bit in NV50 fan duty readback | [7 Dec](https://lore.kernel.org/nouveau/20261207181439.45501-1-xnderv@yandex.com/) | [180734](https://patchwork.freedesktop.org/series/180734/) | — |
| [PWM v3 2/2](v3-0002-drm-nouveau-therm-gf119-mask-pwm-update-bit.patch) | Apply the same fix to GF119 | [7 Dec](https://lore.kernel.org/nouveau/20261207181439.45501-2-xnderv@yandex.com/) | [180734](https://patchwork.freedesktop.org/series/180734/) | — |
| [MEMX 1/2](v1-0001-drm-nouveau-pmu-propagate-memx-send-errors.patch) | Return a failed PMU submission before reading the reply | [15 Dec](https://lore.kernel.org/dri-devel/20261215132447.5f503a90-1-xnderv@yandex.com/) | [780259](https://patchwork.freedesktop.org/patch/780259/) | — |
| [MEMX 2/2](v1-0002-drm-nouveau-fb-propagate-gf100-ram-exec-errors.patch) | Propagate `ram_exec()` errors from `gf100_ram_prog()` | [15 Dec](https://lore.kernel.org/dri-devel/20261215132447.5f503a90-2-xnderv@yandex.com/) | [780258](https://patchwork.freedesktop.org/patch/780258/) | — |

[MEMX series](https://patchwork.freedesktop.org/series/181663/) · [First change](https://github.com/xnderv/nouveau-fix/commit/7acba3c) · [Second change](https://github.com/xnderv/nouveau-fix/commit/2c44a6d) · [Related clock error handling by Francesco Magazzu](https://lore.kernel.org/nouveau/20260727152821.128432-1-postadelmaga@gmail.com/)

## Check a kernel tree

From the repository root, point this command at the kernel’s Nouveau directory **before** applying the lab series.
Patch 0007 changes the surrounding MEMX code and can prevent exact matching afterwards.
It writes logs to a temporary directory and leaves the kernel sources unchanged.

```bash
bash lab/apply-tester-series.sh /path/to/linux/drivers/gpu/drm/nouveau "$(mktemp -d)" --check-upstream
```

| Result | Build behavior |
|---|---|
| `already present` | Skip this fix, including exact backports. |
| `would apply` | Apply it before the Fermi patches. |
| `does not match in either direction` | Stop the build for inspection. The check alone continues and returns an error. |

Track acceptance per row. Keep a fix in the [builder](../../lab/apply-tester-series.sh)
while any supported kernel still needs it. A distribution can backport fixes independently.

[Earlier submission notes](https://github.com/xnderv/nouveau-fix/blob/a12456752a2d8bf97ee708aed5b50d795565692a/docs/upstream/README.md) · [Archived investigations](https://github.com/xnderv/nouveau-fix/tree/0aed03ec3ac883e4e0b3881f77688dd000ca4394/docs/upstream)
