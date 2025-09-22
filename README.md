# Lab Pods Plugin

In many network-centric CTFs each team is provisioned with its own isolated
"lab pod"—a dedicated sandbox that contains the challenge services and
supporting infrastructure. Navigation information, hostnames, and credentials
therefore differ from team to team. The Lab Pods plugin captures that
architecture inside CTFd: it lets administrators provision pods, assign them to
teams, and publish pod-aware instructions that other plugins can reuse.

The Lab Pods plugin adds first-class support for assigning lab infrastructure to
teams inside CTFd. Administrators can create "pods", associate them with teams,
and publish shared markdown instructions that automatically substitute
`:pod_id:` tokens.  Other plugins (for example, pod-specific challenge types) can
query the current user's pod via the helper utilities provided here.

## Features

- Admin UI for creating, updating, and deleting pods.
- Optional global markdown instructions, rendered to competitors with
  `:pod_id:` substitutions.
- Utility helpers `get_team_pod_id` and `substitute_pod_tokens` imported by
  dependent plugins.
- Translated competitor view (English / Japanese) for the `/lab/pod` page.

## Installation

Clone this repo into your `CTFd/plugins/` directory then start/restart your CTFd instance.

```bash
git clone https://github.com/mochipon/CTFd_lab_pods.git
```
