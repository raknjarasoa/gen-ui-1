# Repository Guidelines

## Project Structure

`package.json` is the only project file in the initial scaffold. It declares `index.js` as the package entry point, but that file has yet to be created. The project has no source, test, or asset directories. When adding the first implementation, update the `main` field if the entry point uses a different path. Document where new modules, tests, or assets belong as those directories appear.

## Build, Test, and Development

- Run `npm run` from the project root to list the configured scripts.
- `npm test` currently prints “Error: no test specified” and exits with status 1. Replace the placeholder with a working test command when adding the first test suite.
- The project has no dependencies, build script, or local development command. If your change introduces a build or a runnable app, add the corresponding npm script and document how to use it.

## Coding Style and Naming

Use two spaces for indentation in `package.json` and keep the existing key layout when editing it. The project has no configured formatter, linter, or source file naming convention.

## Testing

There is no test framework or coverage target yet. For bug fixes, reproduce the issue through the affected user flow before editing. Record the reproduction steps and how you verified the fix.

## Commits and Pull Requests

Use short, imperative commit subjects. In pull requests, describe what changed and how you verified it. Link a related issue when available and include screenshots for visible UI changes.
