# Binary Package Matching and Recompilation Decision Logic

This document details the code logic that determines whether binary packages can be used or if packages need to be recompiled from source in Portage.

## Overview

Portage's binary package system must decide whether an available binary package is compatible with the current system configuration, or if the package must be rebuilt from source. This decision involves comparing USE flags, dependencies, and other metadata between the binary package and what would be built from the ebuild.

## Core Components

### 1. Main Decision Logic (`lib/_emerge/depgraph.py`)

The primary decision logic resides in the `_select_pkgs()` method (lines ~7600-8100), which iterates through available package candidates and determines which one to use.

#### Binary Package Filtering Process (lines 7979-8054)

The code filters binary packages through several checks:

```python
# Check 1: Is this a built/binary package?
if pkg.built:
    # Check 2: Is this binary excluded by useoldpkg atoms?
    if useoldpkg_atoms and not self._useoldpkg_atoms_match(pkg, useoldpkg_atoms):
        continue  # Skip this binary

    # Check 3: USE flag compatibility check
    if reinstall_use or (not installed and respect_use):
        reinstall_for_flags = self._reinstall_for_flags(...)
        if reinstall_for_flags:
            # Binary incompatible - mark as ignored
            self._dynamic_config.ignored_binaries[pkg] = {
                'respect_use': reinstall_for_flags
            }
            continue

    # Check 4: Dependency compatibility check
    if binpkg_changed_deps and self._changed_deps(pkg):
        self._dynamic_config.ignored_binaries[pkg]["changed_deps"] = True
        continue
```

### 2. USE Flag Comparison Logic (`_reinstall_for_flags()`, lines 2951-2978)

This is the **critical method** that determines if a binary package's USE flags are compatible with current configuration.

#### Method Signature
```python
def _reinstall_for_flags(
    self, pkg, forced_flags, orig_use, orig_iuse, cur_use, cur_iuse
):
    """
    Returns a set of incompatible flags if rebuild needed, or None if compatible.

    Parameters:
    - pkg: The package being evaluated
    - forced_flags: USE flags that are forced/masked by profile (excluded from comparison)
    - orig_use: USE flags that the binary package was built with
    - orig_iuse: IUSE flags available when binary was built
    - cur_use: USE flags that would be used if building from ebuild now
    - cur_iuse: IUSE flags available in current ebuild
    """
```

#### Decision Tree

The method follows different comparison strategies based on configuration:

**Mode 1: Full USE Flag Comparison (`--newuse` or `binpkg_respect_use=y/auto`)**

```python
if newuse or (binpkg_respect_use and not changed_use):
    # Step 1: Find all IUSE flags that changed
    flags = set(orig_iuse)
    flags ^= cur_iuse  # XOR: flags added or removed from IUSE
    flags -= forced_flags  # Exclude profile-forced flags

    # Step 2: Find flags whose enabled/disabled state changed
    orig_enabled = orig_iuse.intersection(orig_use)  # Originally enabled
    cur_enabled = cur_iuse.intersection(cur_use)     # Currently enabled
    flags |= orig_enabled ^ cur_enabled              # XOR: flags that toggled

    if flags:
        return flags  # Rebuild needed due to these flag changes
```

This mode detects:
- Flags added to or removed from IUSE
- Flags that changed from enabled to disabled or vice versa

**Mode 2: Changed-Use Comparison (`--reinstall=changed-use` or `binpkg_respect_use=y/auto`)**

```python
elif changed_use or binpkg_respect_use:
    # Only compare flags that were ENABLED in the binary
    flags = set(orig_iuse)
    flags.intersection_update(orig_use)  # Only flags that were enabled

    # Check if these enabled flags are still enabled
    flags ^= cur_iuse.intersection(cur_use)  # XOR: compare states

    if flags:
        return flags  # Rebuild needed
```

This mode only detects:
- Previously enabled flags that are now disabled
- Does NOT care about disabled flags becoming enabled
- Does NOT care about IUSE additions

**Mode 3: No Comparison (binary accepted regardless of USE flags)**

```python
return None  # Binary is compatible
```

This occurs when:
- `--binpkg-respect-use=n` is set
- `--usepkgonly` is set (forced binary-only mode)

### 3. USE Flag Data Structures (`lib/_emerge/Package.py`)

#### Binary Package USE Flags (lines 684-715)

For **built packages** (binaries), USE flags are extracted from package metadata:

```python
def _init_use(self):
    if self.built:
        # Binary package: USE is fixed from when it was built
        use_str = self._metadata["USE"]  # Stored in binary metadata
        is_valid_flag = self.iuse.is_valid_flag
        enabled_flags = [x for x in use_str.split() if is_valid_flag(x)]
        self._use = self._use_class(self, enabled_flags)
```

#### Ebuild Package USE Flags

For **ebuild packages** (source), USE flags are calculated from current configuration:

```python
    else:
        # Ebuild package: USE is calculated from system config
        use_str = self._get_pkgsettings()["PORTAGE_USE"]
        self._use = self._use_class(self, use_str.split())
```

The `PORTAGE_USE` variable contains the final calculated USE flags based on:
- Global USE settings (`/etc/portage/make.conf`)
- Package-specific USE settings (`/etc/portage/package.use`)
- Profile defaults
- USE dependencies from other packages

### 4. Configuration Parameters (`lib/_emerge/create_depgraph_params.py`)

#### `--binpkg-respect-use` Parameter (lines 46-54)

Controls whether binary packages are checked for USE flag compatibility:

```python
binpkg_respect_use = myopts.get("--binpkg-respect-use")
if binpkg_respect_use is not None:
    myparams["binpkg_respect_use"] = binpkg_respect_use
elif "--usepkgonly" not in myopts:
    myparams["binpkg_respect_use"] = "auto"  # Default: auto
```

**Values:**
- `"y"`: Strict USE checking - reject binaries with any USE differences
- `"n"`: No USE checking - accept binaries regardless of USE flags
- `"auto"`: Smart checking - enabled by default, respects `--newuse` and `--reinstall=changed-use`

#### `--binpkg-changed-deps` Parameter (lines 195-202)

Controls whether binary packages are rejected if their dependencies have changed:

```python
binpkg_changed_deps = myopts.get("--binpkg-changed-deps")
if binpkg_changed_deps is not None:
    myparams["binpkg_changed_deps"] = binpkg_changed_deps
elif "--usepkgonly" not in myopts:
    myparams["binpkg_changed_deps"] = "auto"  # Default: auto
```

**Values:**
- `"y"`: Strict dependency checking
- `"n"`: No dependency checking
- `"auto"`: Smart checking (default)

### 5. Identical Binary Detection (lines 7781-7794)

Prevents unnecessary reinstallation of identical packages:

```python
identical_binary = False
if pkg.type_name != "ebuild" and matched_packages:
    if usepkg and pkg.installed:
        for selected_pkg in matched_packages:
            if (
                selected_pkg.type_name == "binary"
                and selected_pkg.cpv == pkg.cpv
                and selected_pkg.build_time == pkg.build_time  # Key comparison
            ):
                identical_binary = True
                break
```

**How it works:**
- Compares `build_time` metadata between installed package and binary
- If build times match, the packages are byte-for-byte identical
- Prevents reinstalling the exact same binary that's already installed

### 6. Changed Dependencies Check (lines 8036-8053)

Validates that binary package dependencies haven't become outdated:

```python
installed_changed_deps = False
if installed and (changed_deps or changed_deps_report):
    installed_changed_deps = self._changed_deps(pkg)

if (installed_changed_deps and changed_deps) or (
    not installed
    and binpkg_changed_deps
    and self._changed_deps(pkg)
):
    # Binary package has outdated dependencies
    self._dynamic_config.ignored_binaries[pkg]["changed_deps"] = True
    continue  # Reject binary, rebuild from source
```

The `_changed_deps()` method compares:
- `DEPEND` strings (build-time dependencies)
- `RDEPEND` strings (runtime dependencies)
- `PDEPEND` strings (post-merge dependencies)
- `BDEPEND` strings (build-time host dependencies, EAPI 7+)

If any dependency string differs between the binary and current ebuild, the binary is rejected.

## Complete Decision Flow

Here's the complete decision flow when Portage encounters a binary package:

```
1. Is package built/binary?
   NO → Skip binary-specific checks, proceed with ebuild
   YES → Continue to step 2

2. Is binary excluded by useoldpkg atoms?
   YES → Skip this binary, try next candidate
   NO → Continue to step 3

3. Should we check USE flags? (binpkg_respect_use != "n")
   NO → Skip to step 5
   YES → Continue to step 4

4. USE Flag Compatibility Check
   a. Extract binary's USE flags from metadata
   b. Calculate current system's USE flags
   c. Call _reinstall_for_flags() to compare
   d. Incompatible flags found?
      YES → Mark binary as ignored, try next candidate
      NO → Continue to step 5

5. Should we check dependencies? (binpkg_changed_deps != "n")
   NO → Skip to step 7
   YES → Continue to step 6

6. Dependency Compatibility Check
   a. Compare DEPEND, RDEPEND, PDEPEND, BDEPEND strings
   b. Dependencies changed?
      YES → Mark binary as ignored, try next candidate
      NO → Continue to step 7

7. Is this an identical binary to what's installed?
   a. Compare build_time metadata
   b. Identical?
      YES → Skip reinstall
      NO → Continue to step 8

8. Binary package is compatible - use it!
```

## Key Metadata Fields

Binary packages store these critical metadata fields (lib/portage/dbapi/bintree.py, lines 71-122):

- `USE`: Space-separated list of USE flags the binary was built with
- `IUSE`: Space-separated list of USE flags available when built
- `BUILD_TIME`: Unix timestamp when binary was built
- `DEPEND`, `RDEPEND`, `PDEPEND`, `BDEPEND`: Dependency strings
- `CHOST`: Target architecture (e.g., x86_64-pc-linux-gnu)
- `EAPI`: EAPI version used when building

## Examples

### Example 1: USE Flag Mismatch

**Scenario:**
- Binary package built with: `USE="ssl -debug"`
- Current system config: `USE="ssl debug"`
- `--binpkg-respect-use=auto` (default)
- `--newuse` flag is set

**Decision Process:**
1. Binary package found, proceed to USE check
2. `_reinstall_for_flags()` called with:
   - `orig_use = ["ssl"]`
   - `cur_use = ["ssl", "debug"]`
   - `orig_iuse = ["ssl", "debug"]`
   - `cur_iuse = ["ssl", "debug"]`
3. Mode 1 comparison (--newuse):
   - IUSE unchanged: `{"ssl", "debug"} XOR {"ssl", "debug"} = {}`
   - Enabled flags changed: `{"ssl"} XOR {"ssl", "debug"} = {"debug"}`
4. Result: `{"debug"}` returned - binary rejected, rebuild from source

### Example 2: IUSE Addition

**Scenario:**
- Binary package built with: `IUSE="ssl debug"`
- Current ebuild has: `IUSE="ssl debug test"`
- `--binpkg-respect-use=auto` (default)
- `--newuse` flag is set

**Decision Process:**
1. `_reinstall_for_flags()` called
2. Mode 1 comparison:
   - IUSE changed: `{"ssl", "debug"} XOR {"ssl", "debug", "test"} = {"test"}`
3. Result: `{"test"}` returned - binary rejected, rebuild from source

### Example 3: Compatible Binary

**Scenario:**
- Binary package built with: `USE="ssl -debug"`
- Current system config: `USE="ssl -debug"`
- All metadata matches

**Decision Process:**
1. USE flags match exactly
2. Dependencies unchanged
3. Binary accepted and used

### Example 4: Identical Binary Detection

**Scenario:**
- Binary package with `BUILD_TIME=1234567890` is installed
- Same binary package with `BUILD_TIME=1234567890` is available
- User runs `emerge --update @world`

**Decision Process:**
1. Binary package found
2. Identical binary check: installed `BUILD_TIME` == binary `BUILD_TIME`
3. Result: Skip reinstallation, package already installed

## Command-Line Options Impact

| Option | Effect on Binary Usage |
|--------|------------------------|
| `--usepkg` | Enable binary package usage (default for `emerge -g`) |
| `--usepkgonly` | Only use binaries, never build from source, disable USE/dep checks |
| `--getbinpkg` | Download binaries from remote repositories |
| `--binpkg-respect-use=y` | Strict USE checking - reject on any USE difference |
| `--binpkg-respect-use=n` | Ignore USE flags completely |
| `--binpkg-respect-use=auto` | Smart USE checking (default) |
| `--binpkg-changed-deps=y` | Strict dependency checking |
| `--binpkg-changed-deps=n` | Ignore dependency changes |
| `--newuse` | Rebuild if any USE flags changed (IUSE or enabled/disabled) |
| `--reinstall=changed-use` | Rebuild only if enabled USE flags changed |

## Related Test Cases

The test suite includes binary package USE flag matching tests:

**File:** `lib/portage/tests/resolver/test_autounmask_binpkg_use.py`

This test demonstrates how binary packages are selected based on matching USE flags with USE dependencies, validating the decision logic described in this document.

## Summary

The binary package decision system is a multi-layered compatibility checker that:

1. **Extracts** the binary package's USE flags from stored metadata
2. **Calculates** the current system's desired USE flags from configuration
3. **Compares** IUSE changes and enabled flag differences
4. **Validates** dependencies haven't changed since binary was built
5. **Checks** for identical binaries using build_time metadata
6. **Respects** configuration parameters (binpkg_respect_use, binpkg_changed_deps)
7. **Decides** whether to use the binary or rebuild from source

The goal is to ensure that binary packages are only used when they are truly compatible with the current system configuration, preventing subtle bugs from USE flag or dependency mismatches while maximizing binary package reuse for efficiency.
