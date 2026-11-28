<!-- TODO(team): add docs/assets/banner.png (the Dexraflow wordmark). The page reads well without it: the alt text stands in. -->
<p align="center"><img src="docs/assets/banner.png" alt="Dexraflow"></p>

<p align="center"><b>Catch and fix the demo requests nobody answered. Then improve your setup by asking in plain words.</b></p>

<p align="center">
  <a href=".github/workflows/ci.yml"><img src="https://github.com/dexraflow/dexraflow/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue" alt="MIT licence"></a>
  <img src="https://img.shields.io/badge/python-3.10%20to%203.12-blue" alt="Python 3.10 to 3.12">
</p>

<!-- TODO(team): record docs/assets/demo.gif from `dexraflow demo --short --mask` (scripts/record-demo.sh), then uncomment:
<p align="center"><img src="docs/assets/demo.gif" alt="The short demo"></p>
-->

The short demo runs on made-up data: five demo requests come in and four are stuck, Dexraflow
reports what it would do, then fixes them once the rules are on, and one change is approved
and one undone.

**What it is:** a command-line tool that follows each demo request from the form to the first
logged reply, and fixes or reports the ones that got stuck.<br>
**Who it is for:** teams that take demo requests through HubSpot forms, or through any tool that
can send a webhook, and reply from HubSpot.<br>
**Status:** developer preview, version 0.3.0. It runs on your own machine.
