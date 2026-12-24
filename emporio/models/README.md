Small models that run on this computer all the time:

- `melspectrogram.onnx`, `embedding_model.onnx`: sound to speech features. Google's speech
  embedding, as packaged by [openWakeWord](https://github.com/dscripka/openWakeWord) (Apache 2.0).
- `wake_emporio.npz`: trained for this app to recognize one word, "Emporio".
- `silero_vad.onnx`: is someone speaking? [Silero VAD](https://github.com/snakers4/silero-vad) (MIT).
