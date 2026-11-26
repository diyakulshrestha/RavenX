# Universal CI/CD Platform — MVP v2

Scans nested folders in public GitHub repositories and identifies multiple project components. Automated execution is provided for Python, Node.js and Java Maven projects using Docker.

## Requirements
- Python 3.10+
- Git
- Docker Desktop running

## Run
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:5001

## Current supported checks
- Python: install dependencies, discover and run pytest tests.
- Node.js: npm install/ci, run `npm test` if defined, run `npm run build` if defined.
- Java Maven: Maven dependency resolution, `mvn test`, and package build.

Java Gradle and standalone Dockerfile projects are not executed in this version. Projects with no test script are marked `NO_TESTS_FOUND`, not test-passed.

## Security
Hackathon demonstration only. Docker containers have resource limits and reduced Linux capabilities, but Docker is not a perfect security boundary. Do not expose this app publicly or run untrusted code on a machine with secrets. A production service needs hardened disposable VMs/sandboxing, strict network and resource controls, queueing, monitoring and secrets isolation.
