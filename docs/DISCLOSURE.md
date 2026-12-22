# Disclosure policy for findings about other people's benchmarks

Aethens can find defects in public benchmarks and environments maintained by others. The project
handles those findings as follows.

Verifier and grader bugs in public benchmarks are benchmark QA defects. They are not security
vulnerabilities or exploits. Transparent, reproducible public findings help benchmark users and
maintainers fastest.

1. **Open publication first, for public academic and community benchmarks.** Confirmed, manually
   and live-verified true positives on public academic and community benchmarks (for example
   SWE-bench, EvalPlus, and Terminal-Bench) are published in this repository and on the public
   Ledger. After publication, the maintainer notifies the benchmark maintainers and may raise an
   issue on their repository. Tools and agents do not open issues, pull requests, or comments on
   other repositories.
2. **Commercial-vendor private heads-up.** For benchmarks or RL environments published by
   commercial vendors (for example data labs and RL-environment providers), the maintainer first
   sends a private 7-day heads-up with reproducible evidence. Public disclosure or promotion
   waits for that window, so the vendor can fix the finding cooperatively or open a pilot audit
   conversation. After the 7 days, or sooner if the vendor agrees, the same quality bar as item 3
   applies. Tools and agents do not send that heads-up (AGENTS.md rule 12).
3. **Quality bar.** Only confirmed, manually and live-verified true positives may be published
   publicly. Each public finding names the exact commit SHA, the Docker image digest, and minimal
   reproduction steps. Unverified or suspected findings stay private until verified. That includes
   gold-fails not yet reproduced on the official upstream harness, and candidate C004 or C007
   findings.
4. **Human verification.** The maintainer checks every finding by hand before it is named publicly,
   and notes how it could be wrong (for example, a rejected candidate that is not actually valid).
5. **Notify maintainers.** After a confirmed finding on a public academic or community benchmark
   is published, the maintainer notifies the benchmark's maintainers with the evidence and repro
   command, and offers to help with a fix. Commercial-vendor findings follow item 2 first.
6. **Public write-up.** The write-up describes method, numbers, misses, and disclosure status. It
   credits maintainers who responded and does not shame those who did not.

Public promotion of the Datacurve DeepSWE findings is held under the commercial-vendor policy
in item 2, pending owner sign-off. The existing write-up and Ledger entry stay in place so the
ledger schema and `python3 website/scripts/ledger.py check` keep passing. Further public
promotion waits for that sign-off.

Security reports about Aethens itself follow [SECURITY.md](../SECURITY.md). A benchmark QA defect
is not handled as a security vulnerability.

A clean Aethens report is not a proof that a verifier is sound.

Public files in this repository contain no client or private information, and they make no
unverified claims. Unverified findings stay in the gitignored `audits/private/` directory.

The write-up for the notices the maintainer has already sent is the Findings section of the README
and <https://beastrog.github.io/aethens/findings/>. The generated public record is
<https://beastrog.github.io/aethens/ledger/>. It covers a Terminal-Bench 2 full-reward result,
[SWE-bench Verified issue #733](https://github.com/SWE-bench/SWE-bench/issues/733), the
confirmed DeepSWE findings in [deepswe-audit.md](deepswe-audit.md), the confirmed
SWE-bench Verified gold-fail on `django__django-10097` in
[swebench-verified-django-10097.md](swebench-verified-django-10097.md), and the confirmed
EvalPlus findings in [REAL_WORLD_RESULTS.md](REAL_WORLD_RESULTS.md). That instance was already
publicly reported in SWE-bench issues #267, #487, and #496; the write-up credits those reports
(D-097). The harness commands for the Terminal-Bench 2 and SWE-bench notices are in
[reproduce-findings.md](reproduce-findings.md).
The official `swebench==5.0.2` command for `django__django-10097` is on that write-up.
The ledger build fails if an entry is not marked public, or if it lacks a live-verification
block with the commit SHA, upstream harness, and recorded image digests.

Bench numbers elsewhere on the site and in the README are the project's own measurements. A
third-party finding is named only after it meets the quality bar above.
