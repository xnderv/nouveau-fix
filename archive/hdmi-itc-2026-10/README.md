# HDMI IT content experiment on GF114

On 21 October 2026 we tested whether tagging HDMI output as graphics content affected text rendering on a GTX 560 Ti connected to an MSI MPG271QX OLED. An NVIDIA 390 trace from this card showed the IT content flag set in the AVI InfoFrame. [Lab notes](../../docs/2026-10-21/results-2026-10-21.md)

The [experimental patch](0005-LAB-hdmi-avi-itc.patch) adds the module parameter `lab_hdmi_itc` (default 0). Setting it to 1 marks the content as graphics the next time the HDMI output is enabled. The [toggle script](itctest.sh) cycles the output and reads back the GPU's HDMI registers.

The [DDC/CI comparison](ddctest.sh) read the monitor's settings with the flag off, on and off again. All three reports are byte-for-byte identical. The measurements cover the settings exposed by this monitor over DDC/CI. Text sharpness was not measured. [Original readings and monitor identification](ddc-20261021-231641/)
