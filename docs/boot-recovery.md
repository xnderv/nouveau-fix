# Return to the distribution driver

The [tester installer](../lab/tester-build.sh) adds a separate module for the running kernel
and updates its boot image. It **does not set up automatic rollback**. Before installing,
keep a working kernel without the tester module or another way to reach a shell.

## If you can reach a terminal

Run these commands from the checkout on the **kernel where you installed the module**.

```bash
uname -r
bash lab/tester-build.sh remove
```

Check the output for boot image errors. If the script found no image tool, follow
your distribution’s instructions to rebuild the initramfs for that kernel.
Remove any tester-specific boot options you added. Reboot and check `modinfo -n nouveau`.
The path should no longer contain `updates/nouveau-fix`.

## If the screen goes black or the machine freezes

1. Boot a known working kernel if available. Running `remove` there affects only that
   kernel. Record which kernel needs recovery.
2. To reach a shell on the affected kernel, edit that boot entry **for one boot**
   and append [`module_blacklist=nouveau`](https://docs.kernel.org/admin-guide/kernel-parameters.html).
   This prevents Nouveau from loading. Use a text console or an existing SSH connection
   if the desktop is unavailable.
3. Confirm `uname -r` and follow the removal steps above. If you cannot reach a shell,
   use your distribution’s rescue environment.

[Reporting a freeze](TESTING-core.md#what-to-send) · [Separate lab machine setup](https://github.com/xnderv/nouveau-fix/blob/a12456752a2d8bf97ee708aed5b50d795565692a/docs/boot-recovery.md)
