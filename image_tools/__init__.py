"""Helpers for the project "How Reliably Are Container Base Images Maintained?".

Modules:
    study      fixed limits of the study (dates, repo-info commit, studied tags)
    repo_info  read the history of Docker Official Images from docker-library/repo-info
    download   download JSON, keep the raw files and record where they came from
    releases   upstream release dates and support dates in one table
    dockerhub  current state of retired tags on Docker Hub
    prepare    inclusion rules and the analysis tables for H1-H4
    tables     load the processed tables with the right types
    plots      charts of the notebook
"""
