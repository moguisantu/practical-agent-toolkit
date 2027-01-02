# Reproduce the Keil handoff sample scan

Compatibility and preflight evidence, not an embedded build, security
certification, endorsement, or evidence that these projects/users have adopted
the checker. Both upstream repositories identify their code as Apache-2.0;
none of their source or generated files is redistributed here.

## Two fixed public checkouts

Run the commands in a separate temporary parent directory **outside this
repository**, and replace `TOOL_CHECKOUT` with the path to this repository.
The network is needed only to obtain the sources. The checker itself is
offline and does not run anything in the sample projects.

```sh
git clone https://github.com/OpenNuvoton/MS51BSP_KEIL.git ms51
git -C ms51 checkout --detach 755eab0353c7bb179f671f6fa6d4a50d0b6cd397
git clone https://github.com/ARM-software/CMSIS-RTX.git rtx
git -C rtx checkout --detach 6c594f94742e22df44f4896d77c7a496d2a9c3a5

python TOOL_CHECKOUT/uv-handoff-check/uvhandoff.py ms51 --json > ms51.json
python TOOL_CHECKOUT/uv-handoff-check/uvhandoff.py rtx --json > rtx.json
```

Both scans are expected to exit 1 because the results contain explicit paths
that do not resolve in the fresh clone; this is not an execution failure.
No changes to, or issue reports filed against, either upstream repository.

## Observed results

Python 3.12.16, Linux x86-64, CLI 0.2.0 candidate, 2027-01-02.
The two checkouts were clean before and after the scan. No Keil compiler,
licensed vendor tools, physical board or upstream workflows were run.

| Source at fixed commit | Projects/targets | Explicit file references | Include directories | Explicit linker files | Findings |
|---|---:|---:|---:|---:|---|
| [OpenNuvoton Keil MS51 BSP](https://github.com/OpenNuvoton/MS51BSP_KEIL/tree/755eab0353c7bb179f671f6fa6d4a50d0b6cd397) | 197/197 | 1051 | 396 | 0 | 81 case-mismatch warnings; one missing-file, one missing-directory |
| [Arm CMSIS-RTX](https://github.com/ARM-software/CMSIS-RTX/tree/6c594f94742e22df44f4896d77c7a496d2a9c3a5) | 9/9 | 27 | 3 | 9 | three missing-file findings for secure-side build artifacts |

### A useful example instead of an invented testimonial

In the MS51 scan, the `MS51DA9AE_MS51BA9AE` variant's
`SampleCode/RegBased/ADC_Bandgap_VDD/Keil/ADC_Bandgap_VDD.uvproj`
has an explicit reference to `Library/StdDriver/src/adc.c` relative
to the variant tree. That file is absent in the pinned clean checkout.
A separate I2C example in the MS51FC family refers to an absent include
directory named `I2C0_Master_Interrupt`. The tool also finds differing
spellings of a `Startup/Keil` folder and source file case. Windows might
tolerate those spelling differences; they are warnings rather than claimed
build failures. These are observations in the downloaded tree, not a diagnosis
of the vendor's intended build or licensing prerequisites.

In the RTX TrustZone examples, the non-secure targets refer to objects named
`CM33_s_CMSE_Lib.o` expected from a preceding secure-target build. They are
absent before builds are run. These three findings describe a precondition of
cross-target handoff, **not three bugs**. The explicit scatter paths resolve
in this pinned checkout. This is why the tools explicitly explain generated
dependencies and avoid claiming that a preflight can replace the compiler.

The output counts are from real reads of the exact pinned projects. Synthetic
regression tests cover deliberate missing linker files, case mismatches,
quote handling, UTF-8/UTF-16/GBK, and other edge cases not observed in those
checkouts. Build coverage and real user feedback are tracked separately.
