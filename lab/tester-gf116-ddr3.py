#!/usr/bin/env python3
"""Check manual and automatic GF116 DDR3 transitions on a three-level card. Run as the desktop user, on AC."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess as sp
import sys
import tarfile
import tempfile
import time
import uuid

PARAM = Path("/sys/module/nouveau/parameters")
BOOT = Path("/proc/sys/kernel/random/boot_id")
LEVELS = ("03", "07", "0f")
CONFIG = {"lab_core":"Y", "lab_mem":"Y", "lab_mem_only":"N", "lab_mem_gen":"1",
          "lab_gov":"0", "lab_gov_nv":"1", "lab_perf_ms":"1000", "lab_nv_hub07mem":"1",
          "lab_nv_xbarmem":"-1"}
BOOT_OPTIONS = ("nouveau.lab_core=1 nouveau.lab_mem=1 nouveau.lab_mem_gen=1 "
                "nouveau.lab_gov=2 nouveau.lab_gov_nv=1")
BAD = re.compile(r"done ret -|LAB ram (?:prog|calc) ret -|does not answer|memory SKIPPED|"
                 r"memory stays at|memory untouched|not at the target|GPU lockup|MMU fault|"
                 r"outside the designed range|job timeout|timed out|error setting pstate|channel .*killed|"
                 r"fifo:.*fault|AER:.*(?:Uncorrected|Fatal)|DPC: containment|"
                 r"LAB gov: -> .*ret -|nouveau .*: gr:.*(?:DATA_ERROR|ILLEGAL_MTHD)", re.I)
BUILD = "LAB build: nouveau-fix "
PROFILE = "LAB GF116 DDR3: 3 partitions"


class Stop(Exception):
    pass


class Incomplete(Stop):
    pass


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return "unavailable"

def save(path, text, append=False):
    with path.open("a" if append else "w") as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())

def note(folder, text):
    print(text, flush=True)
    save(folder/"steps.txt", f"{time.monotonic():.3f} {text}\n", True)

def root(*args, data=None):
    return sp.run(["sudo","-n",*map(str,args)], text=True, errors="replace", timeout=12,
                  input=data, stdout=sp.PIPE, check=True).stdout

def journal(folder, boot, gpu, port, recovery=False):
    text = root("journalctl","-k","-b",boot,"-o","short-monotonic","--no-pager","--no-hostname")
    lines = [row for row in text.splitlines() if gpu in row or (port in row and ("AER:" in row or "DPC:" in row))]
    if not lines:
        raise Incomplete("No GPU journal available for this boot.")
    result = "\n".join(lines)+"\n"
    save(folder/("recovered.log" if recovery else "gpu.log"),result)
    return result

def levels(raw):
    # The driver requests the highest core frequency in each pstate.
    rows = re.findall(r"^([0-9a-f]{2}):\s+.*?\bcore\s+(?:\d+-)?(\d+) MHz .*?\bmemory\s+(\d+) MHz", raw, re.M)
    if tuple(row[0] for row in rows) != LEVELS:
        raise Stop("This helper expects 03, 07 and 0f. Please send clocks.log.")
    table = {level: (int(core), int(mem)) for level, core, mem in rows}
    if not table["03"][1] < table["07"][1] == 324 < table["0f"][1]:
        raise Stop("Expected a middle memory level at 324 MHz.")
    return table


def matches(actual, target):
    return abs(actual - target) * 1000 <= target * 15


def validate_state(raw, level, table):
    match = re.search(r"^AC:\s+.*?\bcore\s+(\d+) MHz .*?\bmemory\s+(\d+) MHz", raw, re.M)
    if not match or not all(matches(int(a), t) for a, t in zip(match.groups(), table[level])):
        raise Stop(f"Unexpected AC clocks at {level}. See clocks.log.")
    return match.group()


def validate_memory(log, level, table):
    before = re.findall(r"LAB GF116 before: \d+ kHz, requested (\d+) MHz",log)
    proof = re.findall(r"LAB GF116 readback: target (\d+) kHz, actual (\d+) kHz",log)
    verified = re.findall(r"LAB gen built .*?: memory at the target, (\d+) kHz on the PLL",log)
    if not before or int(before[-1]) != table[level][1]:
        raise Stop(f"No matching memory request at {level}.")
    if not verified or proof != [(khz,khz) for khz in verified] or not matches(int(verified[-1]), 1000 * table[level][1]):
        raise Stop(f"Missing or inconsistent PLL result at {level}.")
    if not re.search(r"LAB pstate \d+: done ret 0",log):
        raise Stop(f"No successful pstate completion at {level}.")

def check_fault(log):
    for line in log.splitlines():
        if BAD.search(line):
            raise Stop(line.strip())

def check_ac():
    if not any(read(p/"online")=="1" for p in Path("/sys/class/power_supply").glob("*")
               if read(p/"type")=="Mains"):
        raise Incomplete("Connect the AC adapter.")

def governor(value):
    root("tee",PARAM/"lab_gov",data=str(value)+"\n")
    if read(PARAM/"lab_gov")!=str(value):
        raise Stop("Governor setting did not take effect.")


@contextmanager
def manual_start(folder):
    # CONFIG requires lab_gov=0 at entry. Roll back even if the enabling
    # write succeeded but its readback, final GPU log or teardown failed.
    try:
        yield
    except BaseException:
        if read(PARAM/"lab_gov") != "0":
            try:
                governor(0)
            except (Stop,OSError,sp.SubprocessError) as e:
                note(folder,f"Unable to stop governor: {e}. Reboot to the stock image.")
        raise


def run(folder):
    if os.getuid()==0 or not os.environ.get("DISPLAY"):
        raise Incomplete("Use an ordinary desktop terminal with X11 or Xwayland. Do not sudo the script.")
    for tool in ("sudo","journalctl","stdbuf","glxgears"):
        if not shutil.which(tool):
            raise Incomplete("Missing program: "+tool)
    devices = [p for p in Path("/sys/bus/pci/devices").glob("*")
               if read(p/"vendor") == "0x10de" and (p/"driver").resolve().name == "nouveau"]
    if len(devices) != 1:
        raise Incomplete("Expected one NVIDIA GPU bound to nouveau.")
    gpu=devices[0]
    port=gpu.resolve().parent.name
    boot=uuid.UUID(read(BOOT)).hex
    save(folder/"id.txt",f"{boot} {gpu.name} {port}\n")
    check_ac()
    sp.run(["sudo","-v"],check=True)
    ids = " ".join(read(gpu/k) for k in ("vendor","device","subsystem_vendor","subsystem_device"))
    params = {p.name:read(p) for p in PARAM.glob("lab_*")}
    save(folder/"setup.txt",os.uname().release+"\nPCI "+ids+"\n"+"\n".join(f"{k}={v}" for k,v in sorted(params.items()))+"\n")
    log=journal(folder,boot,gpu.name,port)
    for k,v in CONFIG.items():
        if params.get(k)!=v:
            raise Incomplete(f"Expected {k}={v}, got {params.get(k)}. Check the test image and its boot options.")
    if BUILD not in log or PROFILE not in log:
        raise Incomplete("Test build or DDR3 profile not detected. Please send the log without switching clocks.")
    card, = [p for p in (gpu/"drm").glob("card*") if re.fullmatch("card[0-9]+",p.name)]
    minor=int(read(card/"dev").split(":")[1])
    state=Path("/sys/kernel/debug/dri")/str(minor)/"pstate"
    prime="pci-"+re.sub(r"[:.]","_",gpu.name)
    offset=len(log)
    def check_timeouts():
        if read(PARAM/"lab_perf_timeouts") != params.get("lab_perf_timeouts"):
            raise Stop("PMU load query timeout.")
    def snapshot():
        check_ac()
        check_timeouts()
        if gears.poll() is not None:
            raise Stop("glxgears exited.")
        latest=journal(folder,boot,gpu.name,port)
        if not latest.startswith(log):
            raise Incomplete("Journal rotated during test.")
        check_fault(latest[offset:])
        readings=" ".join(f"{key}={read(PARAM/('lab_'+key))}" for key in
                          ("perf_gr","perf_vid","perf_samples","perf_timeouts","gov_temp"))
        save(folder/"perf.log",f"{time.monotonic():.3f} {readings}\n",True)
        return latest
    def clocks(level):
        raw=root("cat",state)
        save(folder/"clocks.log",f"\n{time.monotonic():.3f} target {level}\n{raw}",True)
        note(folder,validate_state(raw, level, table))
    def frames():
        return len(re.findall(r"\b[1-9]\d* frames in [\d.]+ seconds",read(folder/"gears.log")))
    with manual_start(folder), (folder/"gears.log").open("w") as out:
        gears=sp.Popen(["stdbuf","-oL","-eL","glxgears","-info"],stdout=out,stderr=out,
                       env={**os.environ,"DRI_PRIME":prime,"LC_ALL":"C","vblank_mode":"0"})
        try:
            time.sleep(7)
            log=snapshot()
            if not re.search(r"GL_RENDERER\s*=.*(?:NVCF|GF116|555M)",read(folder/"gears.log"),re.I) or not frames():
                raise Incomplete("Could not verify rendering and frame progress on the GF116.")
            initial=root("cat",state)
            save(folder/"clocks.log","initial\n"+initial)
            table=levels(initial)
            active07=bool(re.search(r"^07:.*\*",initial,re.M))
            for idx,level in enumerate(("07","0f","07","03","0f","07","03")):
                check_ac()
                note(folder,"Manual request "+level)
                start=len(log)
                n=frames()
                root("tee",state,data=f"ac:{level}\n")
                time.sleep(1)
                log=snapshot()
                clocks(level)
                for _ in range(6):
                    time.sleep(1)
                    log=snapshot()
                clocks(level)
                if idx==0 and active07 and "LAB GF116 before:" not in log[start:]:
                    note(folder,"Already in 07 at startup. The next 0f request must verify PLL acquisition.")
                else:
                    validate_memory(log[start:], level, table)
                if frames()<=n:
                    raise Stop("No fresh frames at "+level)
            note(folder,"Pausing rendering to clear load while keeping the GPU awake.")
            gears.send_signal(signal.SIGSTOP)
            time.sleep(4)
            log=snapshot()
            start=len(log)
            note(folder,"Enabling the governor and resuming rendering.")
            governor(2)
            n=frames()
            gears.send_signal(signal.SIGCONT)
            for level,limit in (("0f",25),("07",35),("03",35)):
                for _ in range(limit):
                    time.sleep(1)
                    log=snapshot()
                    phase=log[start:]
                    result=re.search(r"LAB gov: -> ([0-9a-f]{2}) .*?ret 0, .*? ([0-9a-f]{2})\s*$",phase,re.M)
                    if result:
                        if result.groups()!=(level,level):
                            raise Stop("Unexpected automatic step: "+result.group())
                        validate_memory(phase, level, table)
                        clocks(level)
                        start=len(log)
                        break
                else:
                    raise Incomplete(f"Automatic {level} not observed. Load or idle time may have been insufficient.")
                if level=="0f":
                    time.sleep(7)
                    log=snapshot()
                    clocks(level)
                    if frames()<=n:
                        raise Stop("No progress under automatic load.")
                    note(folder,"Pausing rendering. Waiting for the two automatic downshifts.")
                    gears.send_signal(signal.SIGSTOP)
            time.sleep(5)
            log=snapshot()
            clocks("03")
        finally:
            if gears.poll() is None:
                gears.terminate()
                gears.send_signal(signal.SIGCONT)
                try:
                    gears.wait(timeout=3)
                except sp.TimeoutExpired:
                    gears.kill()
                    gears.wait()
            time.sleep(2)
            final=journal(folder,boot,gpu.name,port)
        if not final.startswith(log):
            raise Incomplete("Journal rotated during teardown.")
        check_fault(final[offset:])
        check_ac()
        check_timeouts()
        for key,value in {**CONFIG, "lab_gov":"2"}.items():
            if read(PARAM/key)!=value:
                raise Stop(f"Unexpected final setting for {key}.")
        note(folder,"PASS. Automatic core + DDR3 reclocking remains enabled for this boot (lab_gov=2).")
        note(folder,"Boot options for everyday testing (boot configuration unchanged):")
        note(folder,BOOT_OPTIONS)

def pack(folder):
    archive=folder.with_name(folder.name+".tar.gz")
    with tarfile.open(archive,"w:gz") as tar:
        for name in ("id.txt","steps.txt","setup.txt","gpu.log","clocks.log","perf.log","gears.log","recovered.log"):
            p=folder/name
            if p.is_file() and not p.is_symlink():
                tar.add(p,arcname=folder.name+"/"+name)
    print("Please send",archive)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recover",type=Path,help="read the saved boot journal only")
    args=parser.parse_args()
    folder=args.recover.resolve() if args.recover else Path(tempfile.mkdtemp(prefix="gf116-run-",dir=Path.cwd()))
    if args.recover and not (folder/"id.txt").is_file():
        parser.error("Choose the original gf116-run-* directory containing id.txt")
    try:
        if args.recover:
            boot,gpu,port=read(folder/"id.txt").split()
            sp.run(["sudo","-v"],check=True)
            journal(folder,uuid.UUID(boot).hex,gpu,port,True)
            note(folder,"Recovered previous boot. No GPU requests made.")
        else:
            note(folder,"Run directory: "+str(folder))
            run(folder)
    except (Incomplete,KeyboardInterrupt) as exc:
        note(folder,f"INCOMPLETE: {exc or 'interrupted'}. Please send the partial archive.")
        return 2
    except (Stop,ValueError,OSError,sp.SubprocessError) as exc:
        note(folder,f"FAIL: {exc}. Do not retry. Reboot to the stock image.")
        return 1
    finally:
        pack(folder)
    return 0


def interrupted(signum, frame):
    raise KeyboardInterrupt


if __name__=="__main__":
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    sys.exit(main())
