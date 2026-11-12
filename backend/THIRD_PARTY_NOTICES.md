# Third-party notices

## OpenCV Python package

- Package: `opencv-python-headless==4.14.0.94` (version locked in `uv.lock`).
- The Python packaging layer declares MIT. Its complete license text is in [opencv-LICENSE.txt](third_party_notices/opencv-LICENSE.txt).
- The bundled OpenCV binaries use Apache License 2.0. The complete OpenCV and bundled-component notices shipped inside the selected wheel are preserved in [opencv-LICENSE-3RD-PARTY.txt](third_party_notices/opencv-LICENSE-3RD-PARTY.txt). That file includes notices for FFmpeg and other native components distributed by the wheel.
- The dependency is used through `opencv-python-headless`; no GUI libraries are needed by the backend.

The wheel and its notices were inspected in the backend Compose image. Review the full bundled-component notice whenever the pinned wheel version changes.
