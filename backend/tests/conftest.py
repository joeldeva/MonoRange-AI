import os

# Automated tests must not load local native model assets or depend on demo hardware.
os.environ["MONORANGE_FACE_DETECTOR_MODEL_PATH"] = "models/test-model-not-installed.tflite"
os.environ["MONORANGE_FACE_LANDMARKER_MODEL_PATH"] = "models/test-model-not-installed.task"
