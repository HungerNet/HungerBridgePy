# Releases

`findRelease()` finds the HungerBridge jar for a server on
[Modrinth](https://modrinth.com/project/hungerbridge). It needs no client and no token.

```python
from hungerbridge import findRelease

release = findRelease(minecraft_version="1.21.11", loader="paper")
print(release.version_number, release.filename, release.directory)
# 5-alpha.8 HungerBridge-5-alpha.8.jar /plugins
```

`loader` is `paper`, `purpur`, `folia`, `fabric` or `neoforge`. You get the newest release for that
combination, but only from HungerBridge 5.x, the version this library can talk to. For a specific one, pass
its version number: `findRelease("1.21.11", "paper", version="5-alpha.7")`.

A `BridgeRelease` has:

| Field | Description |
| --- | --- |
| `version_number`, `version_type` | `'5-alpha.8'`; `'release'`, `'beta'` or `'alpha'` |
| `filename`, `url`, `size`, `sha512` | the jar |
| `directory` | where it goes: `/plugins` or `/mods` |
| `loader` | the loader you asked for |
| `loaders`, `game_versions` | everything this release supports |
| `version_id`, `date_published` | Modrinth's id and date |

The library doesn't download anything. [Tutorial 09](tutorials/bots/09-updating-hungerbridge.md) downloads
a jar, checks it against `sha512` and installs it.

## Is there an update?

```python
meta = client.getServerMeta()
release = findRelease(meta["minecraft_version"], meta["platform"])
if release.version_number != meta["bridge_version"]:
    print(f"HungerBridge {release.version_number} is available, the server runs {meta['bridge_version']}")
```

## All releases

```python
from hungerbridge.releases import listReleases

for release in listReleases("1.21.11", "paper"):    # newest first
    print(release.version_number, release.date_published)
```

## Errors

| Error | When |
| --- | --- |
| `ValueError` | unknown loader or Minecraft version. The message lists what there is |
| `HungerBridgeNotFound` | there is no HungerBridge 5.x release for this combination, or not the `version` you asked for |
| `HungerBridgeConnectionError` | Modrinth can't be reached |

## Options

`findRelease()` and `listReleases()` also take `timeout`, `session` (a `requests.Session`) and `api_url`
(another Modrinth API address, useful in tests).
