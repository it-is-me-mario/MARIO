"""Read one ICIO year from the OECD's separate R time-series objects."""

from pathlib import Path
import re
from shutil import copyfileobj, which
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pandas as pd

from mario.log_exc.exceptions import WrongFormat, WrongInput

# econA, econB and econVB contain derived coefficients and multipliers.
_FLOW_FILE = re.compile(
    r"^ICIO(?P<release>\d{4})?econ(?:Z|X|OTHER|FD|HFCE|NPISH|GGFC|GFCF|INVNT|"
    r"DPA(?:BR)?|VA(?:exTAX)?)\.(?:rda(?:ta)?|zip)$", re.I,
)
_R_EXTENSIONS = {".rdata", ".rda"}


def is_flow_file(path):
    return _FLOW_FILE.fullmatch(path.name) is not None


def read_oecd_rdata(path: Path, year: int):
    """Collect same-edition components and read just the requested year's flows."""
    runtime = which("Rscript")
    if runtime is None:
        raise WrongInput("Reading OECD .RData requires Rscript (base R) on PATH.")
    search = path if path.is_dir() else path.parent
    files = sorted(p for p in search.rglob("*") if p.is_file() and is_flow_file(p))
    if path.is_file():
        release = _FLOW_FILE.fullmatch(path.name)["release"]
        files = [p for p in files if _FLOW_FILE.fullmatch(p.name)["release"] == release]
    releases = {_FLOW_FILE.fullmatch(p.name)["release"] for p in files}
    if len(releases) != 1:
        raise WrongInput("Select an OECD RData directory containing one release of econZ and econOther.")
    with TemporaryDirectory() as temp:
        root = Path(temp)
        components = []
        for path_in in files:
            if path_in.suffix.lower() in _R_EXTENSIONS:
                components.append(path_in)
                continue
            with ZipFile(path_in) as archive:
                for member in archive.infolist():
                    name = Path(member.filename)
                    if name.suffix.lower() not in _R_EXTENSIONS or "__MACOSX" in name.parts:
                        continue
                    output = root / f"component-{len(components)}.RData"
                    with archive.open(member) as source, output.open("wb") as target:
                        copyfileobj(source, target)
                    components.append(output)
        result = root / "annual.csv"
        script = Path(__file__).with_name("oecd_rdata.R")
        proc = subprocess.run([runtime, "--vanilla", str(script), str(year), str(result),
                               *map(str, components)], capture_output=True, text=True)
        if proc.returncode:
            raise WrongFormat(f"Could not read OECD ICIO RData: {proc.stderr.strip() or proc.returncode}")
        return pd.read_csv(result, index_col=0).fillna(0.0), releases.pop()
