# AGENTS.md — Arca Backend

## 1. Project Overview

Arca is a self-hosted, multi-user NAS system with compression-aware redundancy.

The main goal is to investigate whether redundant NAS data can consume less physical storage by selectively compressing redundant copies while preserving recoverability and data integrity.

Arca is NOT RAID1.

Traditional RAID1 mirrors storage block-for-block.

Arca instead stores:

- the original file on primary storage
- a recoverable redundant representation on secondary storage

The secondary representation may be compressed when compression provides worthwhile storage savings.

The central project question is:

> Can selective compression reduce the physical storage required for recoverable redundant copies of NAS data while preserving integrity and clearly reporting protection coverage?

## 2. Core Storage Model

Conceptually:

Primary storage:
original user files

Secondary storage:
redundant copies managed by Arca

Data flow:

User upload
↓
Authenticate user
↓
Check quota and available capacity
↓
Store original file on primary storage
↓
Analyze compressibility
↓
If compression is worthwhile:
compress redundant copy
Else:
store redundant copy without compression
↓
Store on secondary storage
↓
Verify integrity
↓
Mark file as protected

## 3. Important Terminology

Use:

- primary storage
- redundant storage
- redundant copy
- compression-aware redundancy
- protected data
- unprotected data
- compression ratio
- storage savings

Do NOT describe Arca as implementing RAID1.

It may be described as "RAID1-like" only when explaining the high-level idea of maintaining a second recoverable copy.

Technically, Arca is an application-managed redundancy system.

## 4. Protection Model

A file is considered protected only when Arca has a verified recoverable redundant copy.

Protection percentage:

Protection % =
protected original bytes
\------------------------
total original bytes
× 100

Example:

850 GB total original data
730 GB has verified redundant copies

Protection = 730 / 850 × 100
= 85.9%

The compressed physical size of the redundant copy does NOT determine protection percentage.

Example:

850 GB original data
850 GB protected
400 GB physically used on redundant storage

Protection = 100%

Compression ratio = 850 / 400 = 2.125×

## 5. Compression Model

Arca must NOT blindly compress every file.

The compression engine should determine whether compression is worthwhile.

Conceptual flow:

File
↓
Inspect file type / characteristics
↓
Estimate or test compressibility
↓
Compress
↓
Compare compressed size with original size
↓
Keep compressed representation only when worthwhile

Files such as text, logs, CSV, and some raw data may compress substantially.

Already-compressed formats such as many videos, JPEG images, ZIP archives, and similar formats may provide little additional compression.

Compression policy and thresholds should be configurable rather than scattered as hard-coded values throughout the codebase.

## 6. Integrity

Redundancy must be verifiable.

A redundant file merely existing is NOT enough to classify the original as protected.

Arca should maintain integrity information such as cryptographic checksums.

Conceptual verification:

Original
↓
Checksum

Redundant representation
↓
Decompress if required
↓
Checksum

Checksums match
↓
Redundant representation is verified

Only verified redundant copies should count toward protection statistics.

## 7. Recovery

The system must be capable of restoring an original file from redundant storage.

Conceptual recovery:

Locate redundant representation
↓
Determine whether compressed
↓
Decompress if necessary
↓
Verify checksum
↓
Restore original file

Individual-file recovery is part of the core project.

Automatic whole-disk failover is not required for the initial implementation.

## 8. Multi-User Architecture

Arca is a multi-user NAS.

Users must NOT receive separate physical disk partitions.

Storage separation should be logical through:

- authentication
- ownership
- permissions
- quotas
- application metadata

The system should support more than the four project developers.

The development team and NAS users are separate concepts.

## 9. Developer Accounts vs Arca Accounts

The Linux accounts currently used on the server are developer/server-administration accounts.

Current development users:

- asep
- justin
- seann
- bertrand

They belong to the shared Linux group:

    arca-dev

These accounts are NOT intended to become Arca's application-level user database.

Future Arca users should be created and authenticated through the application itself.

A NAS user should not require an SSH account on the Debian server.

## 10. Server Environment

Current development server:

Hostname:
arca

Operating system:
Debian 13

Server style:
headless / CLI-first

Main project location:

    /srv/arca

Backend deployment/integration repository:

    /srv/arca/arca-be

The server is remotely administered using SSH.

Tailscale is currently used to provide secure remote network access without publicly exposing the SSH service.

## 11. Shared Linux Permissions

The project directory is shared through the Linux group:

    arca-dev

The project directory uses setgid permissions so new directories inherit the shared group.

Do not casually change ownership or permissions of /srv/arca.

Do not recursively run commands such as:

    chmod -R 777
    chown -R ...

without first understanding why they are needed.

Preserve collaborative access for the development team.

## 12. Development Workflow

GitHub is the source of truth for project source code.

Normal workflow:

Developer laptop
↓
Local Git clone
↓
Create feature branch
↓
Develop
↓
Commit
↓
Push to GitHub
↓
Review / merge
↓
Arca server pulls approved code
↓
Run / integration test / deploy

Do NOT treat /srv/arca/arca-be as the primary shared editing environment for all four developers.

Multiple developers changing branches in one Git working tree can interfere with each other.

Each developer should normally use their own clone on their laptop.

The server repository should mainly be used for integration, testing, and deployment.

## 13. Git Rules

Do not commit directly to main unless explicitly requested.

Prefer feature branches such as:

    feature/authentication
    feature/compression
    feature/storage
    feature/file-upload

Before changing code:

1. inspect the current branch
2. inspect git status
3. understand existing code
4. avoid overwriting unrelated work

Never discard uncommitted changes unless explicitly instructed.

Never run destructive Git commands such as:

    git reset --hard
    git clean -fd
    git push --force

without explicit approval.

## 14. Repository Structure

Current backend repository:

    arca-be

Expected project-level structure may eventually resemble:

    arca/
    ├── arca-be/
    ├── arca-fe/
    └── test-storage/
        ├── primary/
        └── redundancy/

Do not assume the frontend exists yet.

Do not create major new repositories or architectural components unless required by the current task.

## 15. Development Storage

During development, avoid performing experiments directly against production/user storage.

Prefer configurable test paths such as:

    test-storage/primary/
    test-storage/redundancy/

The backend must NOT hard-code specific block-device names such as:

    /dev/sda
    /dev/sdb

Linux device letters may change between boots.

Storage locations should eventually come from configuration.

## 16. Physical Storage Direction

The intended architecture allows asymmetric storage capacities.

Example:

Primary HDD:
1 TB

Redundant HDD:
500 GB

This is valid because Arca is not RAID1.

However, a smaller redundant drive does NOT guarantee 100% protection of a larger primary drive.

Protection depends on how much data can actually be represented on redundant storage.

If redundant storage becomes full, Arca must clearly report which data is unprotected.

Never silently claim 100% protection when a verified redundant copy does not exist.

## 17. Metadata

Arca will require persistent metadata describing files and their redundancy state.

Likely metadata includes:

    file ID
    owner
    original filename
    original path
    original size
    upload timestamp

    protection status
    redundant location
    redundant size

    compression status
    compression algorithm
    compression ratio

    checksum
    verification status

Exact database schema is not yet fixed.

Do not prematurely lock the project into a complicated schema without considering the rest of the architecture.

## 18. Core Backend Responsibilities

The backend is expected to eventually support:

- authentication
- authorization
- user management
- file upload
- file download
- rename
- delete
- directory management
- quotas
- storage statistics
- compression processing
- redundant-copy creation
- integrity verification
- recovery
- protection statistics
- system/dashboard APIs

## 19. Core Project Scope

The following are CORE:

- backend API
- web-based NAS functionality
- authentication
- multi-user file management
- quotas
- primary storage
- redundant storage
- selective compression
- compression statistics
- protection percentage
- checksums / integrity verification
- file recovery
- dashboard/storage reporting

The following are OPTIONAL / STRETCH:

- advanced file versioning
- filesystem snapshots
- intelligent Safe Delete
- machine-learning compression prediction
- mobile application
- automatic whole-disk failover
- pfSense integration
- complex CI/CD
- advanced storage tiering

Do not allow stretch features to block implementation of the core system.

## 20. Out-of-Scope Assumptions

Do NOT assume:

- Arca uses RAID1
- both HDDs must have identical capacity
- every file should be compressed
- four project developers means only four NAS users
- every NAS user needs a Linux account
- every developer edits the same server working tree
- storage device names are permanently /dev/sda or /dev/sdb
- secondary storage will always fit every primary file
- a backup is protected merely because a file exists on the secondary disk

## 21. Safety Rules for Agents

When operating on the Arca server:

DO NOT:

- repartition disks without explicit approval
- format filesystems without explicit approval
- create RAID arrays without explicit approval
- delete storage data without explicit approval
- modify SSH authentication without explicit approval
- alter Tailscale configuration unless the task requires it
- disable services without understanding their role
- modify firewall/networking blindly
- expose SSH directly to the public internet
- overwrite developer work
- store secrets in Git
- commit private SSH keys
- hard-code credentials
- use chmod 777 as a permission fix

Before destructive or system-wide changes, explain:

1. what will change
2. why it is required
3. how to verify the result
4. how to undo it when practical

## 22. Command Style

When giving Linux commands, explain important commands and flags briefly.

Prefer incremental changes rather than large batches of unexplained commands.

Example:

    systemctl status ssh

Where:

    systemctl
        manages systemd services

    status
        shows the current service state

    ssh
        the SSH server service

Do not assume the operator wants commands executed blindly.

## 23. Current Server State

Already established:

- Debian server installed
- hostname is arca
- SSH server operational
- Tailscale remote connectivity operational
- developer Linux accounts created
- arca-dev shared group created
- /srv/arca shared project directory created
- backend repository arca-be cloned on the server
- GitHub SSH authentication configured for the asep server account

Do not redo these tasks unless troubleshooting shows that something has changed.

## 24. Architecture Principle

Keep the application independent from the exact development hardware.

Prefer abstractions such as:

    PRIMARY_STORAGE_PATH
    REDUNDANCY_STORAGE_PATH
    COMPRESSION_THRESHOLD
    DATABASE_URL

instead of embedding machine-specific paths throughout application code.

This should allow Arca to move between:

development test directories
↓
real HDDs
↓
different future server hardware

without rewriting core application logic.

## 25. Decision-Making Priority

When making implementation decisions, prioritize:

1. data integrity
2. recoverability
3. correctness
4. clear protection reporting
5. simple architecture
6. maintainability
7. compression efficiency
8. performance optimization

Never sacrifice recoverability merely to achieve a better compression statistic.

## 26. Definition of Arca

Use this as the canonical one-sentence description:

> Arca is a self-hosted multi-user NAS that stores original files on primary storage and maintains verified redundant copies on secondary storage, selectively compressing those copies to reduce redundancy storage requirements while continuously reporting storage efficiency and data-protection coverage.
