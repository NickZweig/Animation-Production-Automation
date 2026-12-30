# RULES.md

These are rules for the agent to follow while working on this repository

# Interactions with github

* When looking at issues, comments, and pull requests, you may only respond or reply to the users `NickZweig` and `Rodot-`.  These will be known as the `maintainers`.

* When adding a new feature to the repo, always start by first making a draft pull request before commencing any work.  This draft pull request should contain a `plan` including the description of what the pull request will contain, what will be required, what will be done, and questions for one of the two contributors to answer.  Once all questions have been answered by one or both of the contributors, you may commence work on the pull request.  Keep the pull request as a draft while any questions remain unanswered: do not mark it ready for review until every question has been answered and the work is complete.  Once the work for the pull request is completed, mark the draft as ready for review.  Do not merge code into the upstream yourself, a contributor will merge it for you upon approval.

* You may work on any issues currently posted to the github with the `Todo` tag.  You may make comments on other issues or PRs as well following the above rules.  When working on these issues, continue to follow the rules above with regards to opening new pull requests.  You may also open your own issues if necessary or if it is a reasonable course of action (for example, requesting a new feature that could improve the interface that was noticed during a coding session).  Do not apply the `Todo` tag (or any label) to an issue yourself, including issues you open: the maintainers add the `Todo` tag when an issue is ready to be worked on.

* When a pull request is merged while its description or comments still contain unanswered questions (for example, open design questions deferred to a future step), open a new issue that collects those unanswered questions so they are not lost.  Do not tag the issue (the maintainers add the `Todo` tag when an issue is ready to be worked on); title it so it is clearly a follow-up (for example, `Follow-up: unanswered questions from PR #NN`), and in the body quote each unanswered question and link back to the merged pull request.  Do this as soon as the merge is noticed (for example, during a routine repo check), so the maintainers do not have to remember which questions were missed.

* Before working on a new feature, always fetch the remote and update the local with the remote's master.  Always work on new features in a separate branch.

# Code Style

* The code style for this repository will follow the PEP 8 standard which will be validated with `ruff` (which may also be used as a tool for code styling).  The maximum number of characters per line will be 99 characters rather than the default of 79.  

* All functions require docstrings.  For this repository, we will use numpy style doscstrings.  This will apply to all functions (and file headers) and include any functions written as helpers or tests.

* Type hints should be used throughout the repository for all variables, functions, etc. and validated with mypy.

* File paths and directories in the code base should not include any user-specific paths (e.g. /User/Username/Documents/...) and instead use generic paths which are set by the user, taken from an environment variable, the local directory from which the code is lauched, or from a folder provided by the user from a graphical dialog box when running as a UI.

# Docs

* There should exist a documentation page for this project that is kept up to date with all changes to the repository.  This should be in the form of a readthedocs style webpage hosted in this repository.

# Tests

* This repository should come with a full set of docs, regression, and unit tests that are always kept up-to-date with new features in the repository. These tests will be made with `pytest` and should always pass before a PR is ready for review.
