# Contributing

Develop on `dev` and open pull requests against `dev`. Keep `main` for tested release sources.

1. Configure a core build with `-DVOXELIER_WITH_EVENGINE=OFF` and run CTest.
2. For rendering, scene previews or packaging, configure the default EVEngine build with the Vulkan SDK and `glslc`.
3. CI runs the core suite on Windows, Linux and macOS, and the trimmed engine suite on the same three platforms.
4. Use fresh output filenames. Keep JSON scenes as the editable source of truth.
5. Update the bilingual guides when a user-facing command, limit or platform claim changes.

See [docs/dev/build.md](docs/dev/build.md) and [docs/release.md](docs/release.md).
