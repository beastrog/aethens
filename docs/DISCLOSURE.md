# Disclosure policy for findings about other people's benchmarks

Aethens can find defects in public benchmarks and environments maintained by others. The project
handles those findings as follows.

Verifier and grader bugs in public benchmarks are benchmark QA defects. They are not security
vulnerabilities or exploits. This policy is a coordinated disclosure policy. It carries no
commercial conditions: a notice is never tied to buying, discussing, or considering any paid
service, and no message about a finding includes a price or a sales deadline.

1. **Private notice first, with the full evidence.** Before a confirmed finding on a public
   open-source benchmark or environment is published, the maintainer of Aethens sends the
   project's maintainers a private notice. The notice contains the full reproducible evidence
   (the commit SHA, the harness or test file used, and the reproduction steps) and, where one is
   available, a suggested fix. It asks for nothing in return. Tools and agents do not send that
   notice (AGENTS.md rule 12).
2. **Standard 28-day window.** The standard window before public disclosure is 28 days from the
   private notice, for public open-source repositories. Maintainers may publish a fix, or agree
   to publication, sooner. If the maintainers are actively working on a fix, or ask for more
   time, the window is extended, typically by 14 to 30 days and longer when they are making
   progress. If a finding is already public through another report, it may be referenced with
   credit to that report.
3. **Quality bar.** Only confirmed, manually and live-verified true positives may be published
   publicly. Each public finding names the exact commit SHA, the Docker image digest, and minimal
   reproduction steps. Unverified or suspected findings stay private until verified. That includes
   gold-fails not yet reproduced on the official upstream harness, and candidate C004 or C007
   findings.
4. **Human verification.** The maintainer checks every finding by hand before it is named publicly,
   and notes how it could be wrong (for example, a rejected candidate that is not actually valid).
5. **Help with a fix.** The private notice offers help with a fix, such as a patch or a pull
   request, if the maintainers want it.
6. **Public write-up.** After the window, a published write-up describes method, numbers, misses,
   and disclosure status. It credits maintainers who responded and does not shame those who did
   not.

Confirmed, live-verified findings on public academic and community benchmarks that are already
published in this repository and on the public Ledger stay published, and their maintainers are
notified with the evidence and the repro command.

Findings about benchmarks or environments published by commercial vendors follow the same
no-strings-attached notice and window. Until the owner signs off, their write-ups and Ledger
entries stay out of this public repository.

Security reports about Aethens itself follow [SECURITY.md](../SECURITY.md). A benchmark QA defect
is not handled as a security vulnerability.

A clean Aethens report is not a proof that a verifier is sound.

Public files in this repository contain no client or private information, and they make no
unverified claims. Unverified findings stay in the gitignored `audits/private/` directory.

The write-up for the notices the maintainer has already sent is the Findings section of the README
and <https://beastrog.github.io/aethens/findings/>. The generated public record is
<https://beastrog.github.io/aethens/ledger/>. It covers a Terminal-Bench 2 full-reward result,
[SWE-bench Verified issue #733](https://github.com/SWE-bench/SWE-bench/issues/733), the confirmed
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
