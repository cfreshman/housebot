# Clock-qualified native echo cancellation

The immediate wake capture path uses native SpeexDSP echo cancellation with separate enrolled physical renderer references. A verified renderer reference is converted to the measured microphone sample-rate domain using SpeexDSP's fractional-rate resampler. The existing native clock evidence supplies the relative rate and the existing waveform alignment supplies the acoustic path. The native source cursor advances by the actual number of samples consumed; updates maintain the native resampler state. A new unqualified route uses the existing baseline; a temporary estimator uncertainty on the same source/capture basis can hold a previously measured rate. The original reference generation, raw microphone, output controls and voice gain remain separate.

The existing Windows native dependency installer checks the resampler's required native symbols as well as the echo-cancellation symbols. Supply the exact trusted dependency for the installation; the source tree does not contain a compiled DLL or a device-specific audio session. An already installed SpeexDSP 1.2.1 library with the standard fractional resampler can be used for the offline regression.

Run the dependency-free source and mapping regression:

    python -B tests/native-reference-rate.py --source-only

For the native generated-only test, use an interpreter with NumPy and SciPy, and provide the path to a native SpeexDSP 1.2.1 library for its architecture:

    python -B tests/native-reference-rate.py --library /absolute/path/to/libspeexdsp.so

On Windows the supplied path is the installed native DLL; on macOS it may be an isolated upstream build. The fixture exercises the current native multi-reference filter with separate generated far-end and near-end signals and known clock mismatch (0, ±25 and ±100 parts per million). It measures known far-only echo reduction by frequency band, near-end transfer, native consumed/output frame counts, dynamic-rate continuity and an actual source-generation change. No microphone, speaker, household recording or private state is accessed. These synthetic results do not establish a physical installation's cancellation quality or replace real acoustic validation.
