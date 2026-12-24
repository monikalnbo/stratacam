# stratacam

PSD-like layered video / camera engine. Model regions and depth first, draw each region separately, composite far-to-near. Camera and lens moves are a separate system: push, pull, pan, orbit, Hitchcock zoom, rack focus.

Python first version. Rust kernel next.

License: APACHENC-1.0 (Apache-2.0 + NO CLAUDE exclusion), source-available, not OSI open source. See LICENSE.

## Install

```bash
pip install -e .
# or
pip install -r requirements.txt
```

## Use in your own script

```python
from stratacam import render_video
render_video("my-video.mp4")
```
