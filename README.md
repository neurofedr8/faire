# faire : "Juste faire le!" 🄯

A lot of Open-Science initiatives talk about open-science and data, here we try to just do it!

Building on [FAIR principles](https://www.gofair.foundation/fair-principles) of research data management which we implement in practice:

- F for findable: datasets metadata and structure are exposed, searchable, lightly duplicated for resilience.
- A for accessible: data can be fetched 
- I for interoperable: use file-based standards (eg. BIDS), use git to manage data for interoperability.
- R for reproducible: everything is run on containers that are part of the data, the call of the containers is logged in commit through datalad-run
We add a last letter:
- E for :
  - executable: FAIR principles don't have to be only words on paper, they can be living in a machine-actionable schema, and tools to operate on that schema.
  - end-to-end: from instruments to data-sharing, and long-term preservation.

The central idea, is that Data Management Plan (DMP) are now requirements in research, why not make that machine actionable.
Current initative [RDA DMP standard](https://rda-dmp-common.github.io/RDA-DMP-Common-Standard/) around machine-actionable DMP (maDMP), is mostly actionable on the administrative aspects, by structuring information for reporting.
We can extend this specification to also action data pipelines from data collection by instruments to data standardization, curation, processing, analysis and sharing.


## DataLad

Tracking of the data, as well as execution of tools/containers rely on DataLad which version structure (and non-annexed metadata) in `git` while large or sensitive files are stored in separate storage remotes with `git-annex`.

## Faire CI (Faire ça)

While the tool can run locally, it's main advantage is to run on a Continuous Integration (CI) platform.
It's been mainly developed around Gitlab, but may be ported to other DevOps / git-hosting platforms with CI. 

This setting allow for:

- decentralized computation: gitlab-runner(s) can live next to the storage, on-site, while the orchestration is central and has no access to the data.
- central observability of decentralized data.
- granular isolation of access through token/credentials: eg. separate runners with different git-repo and git-annex storage access.


## references

It builds on:

- the legacy of [BIDSFlux](https://bids-flux-docs.readthedocs.io/en/latest/) a domain specific proof-of-concept
- newer [STAMPED principles](https://stamped-principles.org/)

See `openspec/changes/madmp-dataops-foundation/` for the specification.

**for the French who were old enough in late nineties**

|La barre de faire quoi?

|[La barre de faire tout!](https://www.youtube.com/watch?v=SeToVbTA_ls)
