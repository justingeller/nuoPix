# Libraries that come with nouPix

`syphon/Syphon.dylib` is the [Syphon framework](https://github.com/Syphon/Syphon-Framework)'s library, unchanged, for Apple silicon and Intel Macs. It is the one in the Python package [syphon-python 0.2.0](https://pypi.org/project/syphon-python/0.2.0/) (`syphon/libs/Syphon.framework/Versions/A/Syphon`). Its licence (BSD, 3 clauses) is in `syphon/LICENSE.txt`. `sharedvideo.py` calls it.

To update it, take the same file from a newer syphon-python, and run `tests/test_share.py` on a Mac. `tests/syphon_server.metallib` is that framework's `default.metallib`: only the tests' sender needs it.
