# Hosted module contract

`yl_run` requires a trusted, stable ELF32 reader, a dedicated 20 KiB slot aligned to eight bytes, a zero-initialized runtime and a synchronous invocation backend. Serialize callers; the busy flag detects reentry, not races. ABI v1 requires both log and time callbacks. The module must preserve AAPCS registers, check the service table, and return normally. This is not a process boundary.

The lower 16 KiB uses identity-mapped ARM addresses starting at `0x015e2000`. Reject misaligned entries and writable executable segments before loading. The last 4 KiB contains two 32-byte guards and a descending stack. Treat slot contents as invalid on any error. The output is assigned only on success; a negative module return is distinct from a loader error.

The Monitor library exports this component but does not automatically execute staged images. The Labs ARM backend is simulation-only. A board backend must establish ownership, synchronize the data and instruction caches, and reconcile the writable alias with the execution address. Neither guard detects an unreturned call.
