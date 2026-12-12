"""Fixed limits of the study, as written in HYPOTHESES.md (Revision 1).

They are in one place so that every step uses the same values.
"""

# The image history is read from this exact commit of docker-library/repo-info. A date alone would not
# give the same data later, for example if the history of the repository were rewritten.
REPO_INFO_URL = "https://github.com/docker-library/repo-info.git"
REPO_INFO_COMMIT = "f1d6822445735df9b9a94551d6afd9131c47c6b6"

OBSERVATION_START = "2024-01-01T00:00:00Z"
OBSERVATION_END = "2026-12-11T16:46:25Z"  # time of REPO_INFO_COMMIT: the snapshot
