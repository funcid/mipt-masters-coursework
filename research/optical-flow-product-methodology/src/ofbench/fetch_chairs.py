"""Download the FlyingChairs control sample, not the whole 33 GB archive."""

import hashlib
import struct
import threading
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fsspec
import numpy as np
import requests
from requests.adapters import HTTPAdapter
from tqdm import tqdm
from urllib3.util.retry import Retry

from ofbench.datasets import ROOT

ARCHIVE = "https://lmb.informatik.uni-freiburg.de/data/FlyingChairs/FlyingChairs.zip"
SPLIT = "https://lmb.informatik.uni-freiburg.de/resources/datasets/FlyingChairs/FlyingChairs_train_val.txt"
SHA256 = "9ae5000eb2caba66b4eb7464a88874330d62105fc29eb94a95f66dff91ba581e"
DEST = ROOT / "flyingchairs"
SUFFIXES = ("img1.ppm", "img2.ppm", "flow.flo")
LOCAL = threading.local()


def sample_ids(content):
    if hashlib.sha256(content).hexdigest() != SHA256:
        raise ValueError("Unexpected FlyingChairs split file")
    labels = np.array(content.split(), dtype=int)
    val = np.flatnonzero(labels == 2) + 1
    train = np.random.default_rng(2026).choice(np.flatnonzero(labels == 1) + 1, len(val), replace=False)
    return {f"{i:05d}": name for name, ids in (("train", sorted(train)), ("val", val)) for i in ids}


def fetch(member):
    target = DEST / Path(member.filename).name
    if target.exists() and zlib.crc32(target.read_bytes()) == member.CRC:
        return
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()
        retries = Retry(total=4, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
        LOCAL.session.mount("https://", HTTPAdapter(max_retries=retries))
    # Fetch the local header and compressed member in one range. ZIP64 extra
    # fields in the central directory need not match the local header.
    start = member.header_offset
    end = start + member.compress_size + 512
    with LOCAL.session.get(ARCHIVE, headers={"Range": f"bytes={start}-{end}"},
                           timeout=60, stream=True) as response:
        response.raise_for_status()
        if response.status_code != 206 or member.compress_type != zipfile.ZIP_DEFLATED:
            raise ValueError("Expected HTTP byte ranges and DEFLATE")
        block = response.content
    name_len, extra_len = struct.unpack_from("<HH", block, 26)
    pos = 30 + name_len + extra_len
    raw = zlib.decompress(block[pos:pos + member.compress_size], -15)
    if len(raw) != member.file_size or zlib.crc32(raw) != member.CRC:
        raise ValueError(f"Corrupt member: {member.filename}")
    target.write_bytes(raw)


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    response = requests.get(SPLIT, timeout=30)
    response.raise_for_status()
    ids = sample_ids(response.content)
    (DEST / "FlyingChairs_train_val.txt").write_bytes(response.content)
    with fsspec.open(ARCHIVE, block_size=32768) as stream, zipfile.ZipFile(stream) as archive:
        members = [archive.getinfo(f"FlyingChairs_release/data/{i}_{suffix}")
                   for i in ids for suffix in SUFFIXES]
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(tqdm(pool.map(fetch, members), total=len(members), mininterval=15))


if __name__ == "__main__":
    main()
