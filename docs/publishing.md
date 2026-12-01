# Publishing Lanes so people can find it

This page answers one question: how does a plugin end up findable, by search, on the plugin **Discover** pages in Claude (claude.ai and the desktop app under Customize > Plugins, Cowork, and the `/plugin` Discover tab in Claude Code), and what does Lanes need to get there. Everything here was read from Anthropic's own documentation and repositories on 2026-12-01, and `claude plugin validate` was run against this repository with Claude Code 2.1.333 on the same day. Anything that is an inference rather than something a page says is marked as one.

The short version: there is one route into the Discover pages for a third-party plugin, and that is a submission to **Anthropic's directory** through the developer portal at [claude.ai/directory/manage](https://claude.ai/directory/manage). A listing there shows up on claude.ai, in Cowork and the desktop app, and reaches Claude Code too. Until then, the repository already works as a marketplace that anyone can add by hand, and its plugin then appears in that person's own Discover list.

## What to do

1. **Add a README inside `plugin/`** (done: `plugin/README.md`). The directory shows the README as the listing's description and blocks a submission without one of at least 40 words outside code blocks. The local validator currently falls back to the repository's root README because `plugin/` has none, but the checklist asks for it in the plugin folder, and a plugin installed from the directory only receives that folder. It should say what Lanes does, how to start ("set up Lanes"), and what it runs and sends: the `SessionStart` hook, and which lanes talk to the Lanes hub or the companion. The security scan looks for behaviour that the README does not disclose.
2. **Add an icon** (done: `plugin/.claude-plugin/icon.png`, 1024 px square). A square PNG, 512 to 2048 px a side, under 2 MB, at `plugin/.claude-plugin/icon.png` or named by `icon` in `plugin.json`. SVG and WebP are refused. The validator warns that the icon is read only once, the first time the plugin is saved or submitted in the portal, so it has to be in place before the first submission.
3. **Fill in the missing manifest fields** (done, with `NCMcClure` as the author and marketplace owner, and `category` and `tags` on the marketplace entry). `author` is the one `claude plugin validate` warns about; `homepage`, `repository`, `icon` and `supportUrl` are the listing fields. The exact JSON is in [Recommended manifest changes](#recommended-manifest-changes). Re-run `claude plugin validate --strict ./plugin` afterwards; it should pass with no warnings.
4. **Decide on the hook line** (done: the text now says "a last line that starts with lanes: in square brackets" and has no brackets of its own). The `echo` hook passes the local validator, but the portal runs extra command checks, and the text contains `[lanes:...]`, which a checker could read as a shell wildcard even inside single quotes. Rewording that bit (for example "a lanes marker line") removes the doubt before the portal ever sees it. See question 5 for the details.
5. **Bump `version` on every release from now on** (ours to do in the repo). `plugin.json` is at `0.3.0` now; until it changes again, both marketplace users and the directory keep serving that copy.
6. **Validate in the developer portal** (needs the owner). Sign in to claude.ai on a paid plan (Pro, Max or Ultra, or as an Owner on Team or Enterprise), connect a GitHub account that can push to the repository, open [claude.ai/directory/manage](https://claude.ai/directory/manage), choose **Submit new**, then **Plugin bundle**, enter the repository with `plugin` as the plugin path, and select **Validate**. Fix anything marked **Blocking** and validate again.
7. **Submit for review** (needs the owner). Answer the data handling questions (personal data, other services, retention, under 18s), confirm the contact email, tick the four acknowledgements, keep **GitHub push webhook** selected, and submit. Setting up the webhook needs admin access to the repository on GitHub. The organisation that submits a repository folder first owns the listing, so submit from the account that should own it long term.
8. **Optionally ask for Verified status for the organisation** (needs the owner). This is separate from the review and needs a paid plan and a proven domain: **Help and appeals** on the **Submissions** page, then **Request verified**.
9. **Keep the manual install instructions in the README** (ours to do in the repo). They stay useful for anyone whose organisation hides the directory, and the claude.ai route (Customize > Plugins > Add > Add marketplace with `NCMcClure/lanes`) is worth adding next to the Claude Code one.

## Recommended manifest changes

For `plugin/.claude-plugin/plugin.json`, add these keys beside the existing ones. The author name is the owner's call; "Lanes contributors" matches the LICENSE and the marketplace owner today, but note that the directory checks `author.name` against existing publishers and brands.

```json
{
  "author": {
    "name": "Lanes contributors",
    "url": "https://github.com/NCMcClure/lanes"
  },
  "homepage": "https://github.com/NCMcClure/lanes",
  "repository": "https://github.com/NCMcClure/lanes",
  "icon": "./.claude-plugin/icon.png",
  "supportUrl": "https://github.com/NCMcClure/lanes/issues",
  "documentationUrl": "https://github.com/NCMcClure/lanes/blob/main/docs/user-guide.md",
  "keywords": [
    "duet",
    "channels",
    "assistant",
    "capture",
    "daily",
    "review",
    "productivity",
    "planning",
    "inbox",
    "news",
    "shopping-list",
    "weekly-review"
  ]
}
```

`category` and `tags` do not exist in `plugin.json`; they would be stripped with a warning. They belong in the marketplace entry, and they only affect the Claude Code marketplace view, since the directory reads `plugin.json` and the README. For `.claude-plugin/marketplace.json`, adding these to the existing `lanes` entry and owner is enough:

```json
{
  "owner": { "name": "Lanes contributors", "url": "https://github.com/NCMcClure/lanes" },
  "plugins": [
    {
      "name": "lanes",
      "source": "./plugin",
      "category": "productivity",
      "tags": ["duet", "channels", "daily-planning", "inbox", "news", "shopping-list", "weekly-review"]
    }
  ]
}
```

The entry does not need its own `author`, `homepage` or `repository`, because the source is a relative path, so Claude Code reads `plugin.json` before install and shows those values. Setting them on the entry would only create a second copy to keep in step. `privacyPolicyUrl` and `termsOfServiceUrl` are left out because the plugin itself ships no server; see the open questions.

## Findings

### 1. What feeds each Discover surface

Claude has one public catalog for plugins and connectors, **Anthropic's directory** ([claude.ai/directory](https://claude.ai/directory)). The Claude Code publishing page says "One listing there reaches people on claude.ai, in Cowork, and in Claude Code" ([Publish and distribute a plugin](https://code.claude.com/docs/en/plugins/publish.md#submit-to-anthropics-directory)).

The surfaces differ in what they read:

- **claude.ai, the desktop app and Cowork.** Customize > Plugins > **Discover** shows "the ones in Anthropic's default marketplaces, the directory, and any your organization provides". Directory plugins appear on Pro, Max, Ultra, Team and Enterprise plans, and on Team and Enterprise an Owner can remove the directory as a source, in which case members don't see it ([Plugins](https://claude.com/docs/plugins/overview.md#find-and-add-a-plugin), [Manage plugins for your organization](https://claude.com/docs/plugins/admin.md#remove-one-of-anthropics-sources)). A marketplace someone adds by hand also lists its plugins "alongside the others".
- **Claude Code.** The `/plugin` **Discover** tab "lists the plugins from your marketplaces", meaning whatever marketplaces that machine has registered. `claude-plugins-official` is added automatically on first interactive start; the community marketplace and any third-party ones have to be added ([Install and manage plugins](https://code.claude.com/docs/en/plugins/install.md), [Anthropic's marketplaces](https://code.claude.com/docs/en/plugins/anthropic-marketplaces.md)). Claude Code 2.1.287 and later also has `/plugin directory` for browsing the directory itself ([Plugin feature support across platforms](https://claude.com/docs/plugins/platform-support.md#compare-installation-sync-and-admin-controls)). A plugin added from the directory on claude.ai arrives in Claude Code as `<name>@synced`.
- **The web.** [claude.com/marketplace](https://claude.com/marketplace/plugins) searches the full catalog, shows install counts and marks some plugins **Anthropic verified**. The directory page says there is no separate Claude Marketplace submission; it is fed by the directory ([Publish to the directory](https://claude.com/docs/directory/publish.md)).

The marketplace repositories in the `anthropics` org are no longer a submission route:

- [`anthropics/claude-plugins-official`](https://github.com/anthropics/claude-plugins-official) (pushed 2026-12-01) says in its README that all plugins are now submitted at claude.ai/directory/manage, that pull requests are not monitored, and that its `marketplace.json` "is being phased out for third-party plugins" and reduced to Anthropic's own. The Claude Code docs add that the official marketplace doesn't take submissions through the portal; a listing there goes through an Anthropic partner contact.
- [`anthropics/claude-plugins-community`](https://github.com/anthropics/claude-plugins-community) (pushed 2026-11-23, marketplace name `claude-community`) describes itself as a read-only mirror, synced nightly from Anthropic's internal review pipeline, of plugins that were "submitted via claude.ai, passed automated security scanning, and been approved for distribution". Its submission link, `clau.de/plugin-directory-submission`, redirects to the directory publishing page. Pull requests are closed automatically.
- The older `claude-code-plugins` marketplace in `anthropics/claude-code` is deprecated.

Inferred from the community README: a plugin accepted into the directory may also appear in the community marketplace, and so in the Claude Code Discover tab of anyone who has added that marketplace. No page says which directory plugins are mirrored or when.

### 2. The submission route

Documented in [Submit your plugin](https://claude.com/docs/plugins/submit.md), [Publish to the directory](https://claude.com/docs/directory/publish.md) and the [plugin pre-submission checklist](https://claude.com/docs/plugins/pre-submission-checklist.md):

- **Where:** the developer portal at [claude.ai/directory/manage](https://claude.ai/directory/manage), **Submit new** > **Plugin bundle**. There is no partner programme to join first. The earlier Claude Console form is no longer supported.
- **Who:** a claude.ai account on Pro, Max, Ultra, Team or Enterprise (not Free). On Team and Enterprise an Owner submits, or on Enterprise a member with the **Directory** permission. The listing belongs to the submitting organisation.
- **Source:** a github.com repository, the plugin path (`plugin` here) and an optional branch or tag to track. The connected GitHub account must be able to push to the repository. A private repository can be validated and submitted, but it must be public before the listing goes live; this one already is.
- **Listing details** are read from `plugin.json` and the README, and change only by editing those and publishing a new version. Fields read for the listing: `name`, `displayName`, `description`, `author`, `version`, `license`, plus `icon`, `documentationUrl`, `supportUrl`, `privacyPolicyUrl` and `termsOfServiceUrl`, which only the directory reads ([manifest reference, directory listing fields](https://code.claude.com/docs/en/plugins/manifest-reference.md#directory-listing-fields)).
- **Form steps:** Source and **Validate**, Listing details, Data handling (personal data, other services, retention, under 18s), Compliance (contact email and four acknowledgements), then Review and submit with a choice of GitHub push webhook or scheduled checks.
- **Blocking requirements** relevant to Lanes: `.claude-plugin/plugin.json` in the submitted folder; a README of at least 40 words in the plugin folder; a `LICENSE` file in the plugin folder or a `license` field (Lanes has `"license": "MIT"`, which is enough); a name in lowercase letters, digits and hyphens that no other organisation uses; no `.DS_Store` or similar files; no symbolic links, submodules or LFS pointers among loaded files; every hook path inside the plugin folder.
- **Warnings only:** missing `description`, `author` or `version`; no icon (from the local validator).
- **Held for a reviewer** (submittable, but a person reads it): a name made only of generic words, a name close to an existing listing or brand, files over 256 KiB or binaries other than images and fonts, more than 512 files (Lanes has 98), scripts the validator cannot follow.
- **Review:** every version gets automated validation and a security scan, and a person reviews a new listing before it goes live. Review time isn't fixed. A first submission that fails the security scan is rejected. Passing versions are published by a reviewer by default; auto-publish may be allowed later.
- **Policies:** every listing must follow the [Anthropic Software Directory Terms](https://support.claude.com/en/articles/13145338-anthropic-software-directory-terms) and the [Software Directory Policy](https://support.claude.com/en/articles/13145358-anthropic-software-directory-policy) (last updated 2026-10-27). The policy's developer section asks for documentation of how the software works, a verified support contact, at least three working example prompts, a test account with sample data where one applies, and a privacy policy for software that collects user data or connects to a remote service.
- **Verified:** there is no application for a listing's label or placement; Anthropic decides both in review. Organisation-level Verified status is requested separately from the portal and needs a proven domain.
- **Limits:** 10 submissions per organisation per 24 hours, one submission per repository folder, and the first organisation to submit a folder holds it.

### 3. What search matches on, and which fields exist

What is documented about search is thin:

- Claude Code's `/plugin` Discover tab: "you can type to search". The Installed tab filters "by name or description". No page lists the fields Discover search reads.
- `marketplace.json` entry `tags`: "Free-form tags for search". `category`: "Free-form category for organizing the catalog" ([Marketplace reference](https://code.claude.com/docs/en/plugins/marketplace-reference.md#plugin-entries)).
- `plugin.json` `keywords`: "Discovery tags".
- claude.ai Discover and claude.com/marketplace: no page says what their search matches.

Inferred: name, `displayName` and `description` are the fields every listing shows, so they are the safest place for the words people will search for ("daily planning", "inbox", "shopping list"). `keywords` is the only tag-like field the directory can see, since it reads `plugin.json` and not `marketplace.json`.

Fields today, against the current schema:

| Field | `plugin.json` | `marketplace.json` entry | Lanes has it |
|---|---|---|---|
| `name`, `description` | yes | yes | yes |
| `displayName` | yes | yes | in `plugin.json` |
| `version` | yes | yes (plugin.json wins) | in `plugin.json` |
| `author` (`name`, `email`, `url`) | yes | yes | **no** (validator warning) |
| `homepage` | yes, must be a URL | yes | **no** |
| `repository` | yes | yes | **no** |
| `license` | yes, SPDX | yes | in `plugin.json` |
| `keywords` | yes | yes | yes |
| `icon` | yes, directory only | no (warned as unknown) | **no** (validator warning) |
| `documentationUrl`, `supportUrl` | yes, directory only | no | **no** |
| `privacyPolicyUrl`, `termsOfServiceUrl` | yes, directory only | no | no |
| `category` | no | yes | in the entry |
| `tags` | no | yes | **no** |
| `owner` (`name`, `email`, `url`) | n/a | top level | name only |

For entries with a relative-path source like this one, Claude Code reads the display fields from `plugin.json` before install, and an entry value overrides the `plugin.json` value when both are set.

### 4. Organisation admins, and installing from this repository today

Organisation admins on claude.ai and Cowork (Team and Enterprise Owners, under Organization settings > Plugins & skills) can add plugins with **Sync from GitHub**, **Sync from GitLab**, **Upload a plugin** or **Add marketplace**, then set each plugin to Not available, Available to install, Installed by default or Required ([Manage plugins for your organization](https://claude.com/docs/plugins/admin.md)). Two documented limits matter for Lanes:

- **Sync from GitHub requires a private or internal marketplace repository** on github.com ([Sync your organization's plugins from a repository](https://claude.com/docs/plugins/org-sync.md#plugin-sources-that-organization-sync-accepts)). This repository is public, so an organisation would need its own private copy, or upload the zip. The relative `./plugin` source is an accepted type, and there is no top-level `bin/`, which would make claude.ai refuse the plugin.
- **Add marketplace** in organisation settings is described as "another source of plugins, such as one of Anthropic's catalogs". Whether it takes an arbitrary public GitHub repository is not stated.

Members can still add the repository themselves unless the Owner has turned off **User-created skills**, which also hides the plugin options in their **Add** menu.

For Claude Code fleets, admins register the marketplace with `extraKnownMarketplaces` and turn the plugin on with `enabledPlugins` in managed settings, or in a repository's `.claude/settings.json` for one project ([Manage Claude Code plugins for your organization](https://code.claude.com/docs/en/plugins/org.md)).

How one person installs Lanes today:

- **claude.ai, the desktop app or Cowork:** Customize > Plugins > **Add** > **Add marketplace**, and enter `NCMcClure/lanes` or `https://github.com/NCMcClure/lanes`. Public GitHub repositories are accepted, up to 25 added marketplaces per account. Lanes then appears in that person's Discover list. **Add** > **Upload plugin** with `dist/lanes-plugin.zip` also works. Either way the plugin syncs to Claude Code as `lanes@synced`.
- **Claude Code:** `/plugin marketplace add NCMcClure/lanes`, then `/plugin install lanes@lanes`; or `/plugin install lanes --marketplace NCMcClure/lanes` in a session (2.1.275 and later), or `claude plugin install lanes --marketplace NCMcClure/lanes` from the shell (2.1.292 and later). After the marketplace is added, typing "lanes" on the Discover tab finds it. Auto-update is off by default for third-party marketplaces, so people update with `claude plugin update lanes@lanes`.

### 5. Naming rules, and anything that could get Lanes rejected

Naming, documented in the [manifest reference](https://code.claude.com/docs/en/plugins/manifest-reference.md#name), the [marketplace reference](https://code.claude.com/docs/en/plugins/marketplace-reference.md#reserved-names) and the checklist:

- Plugin names starting with `claude-`, `anthropic-`, `anthropics-` or `cc-plugin-`, names equal to `claude`, `anthropic`, `claude-code` and similar, and names putting `official` beside `claude` or `anthropic` are errors. Having `claude` or `anthropic` as a word anywhere else is a warning.
- The directory also blocks `claude`, `anthropic`, `official`, `plugin`, `mcp` or `test` as the whole name, any reserved marketplace name, a name another organisation already uses (ignoring case and punctuation), and non-ASCII characters. It holds for review a name made only of generic words.
- Reserved marketplace names include `claude-plugins-official`, `claude-community`, the `claudeai-` prefix, `inline`, `builtin`, `skills-dir` and `synced`. The marketplace name `lanes` is clear of all of these.

`lanes` passes every documented rule. Whether it counts as "only generic words", or whether another organisation already has a plugin called `lanes`, can only be seen in the portal.

The `echo` hook:

- **claude.ai chat ignores hooks** without an error; Cowork and Claude Code load them ([platform support](https://claude.com/docs/plugins/platform-support.md#compare-component-support-by-app)). So the hook does nothing in plain chat. The repository's own probe found it does fire in Duet (`docs/duet-capabilities.md`).
- **Local validation:** `claude plugin validate --strict ./plugin` lists the hook under "Provides" with no error or warning. The only findings are the missing `author` and icon.
- **Portal rules:** the checklist blocks hook commands that use a variable other than `${CLAUDE_PLUGIN_ROOT}`, a command substitution, "a wildcard", or an inline program such as `python3 -c`, and holds for review hooks that run non-shell files from the plugin. `echo` with a single-quoted string uses none of these, so by the documented rules it should pass. The one doubt is the `[lanes:...]` in the text: in a shell it is a bracket pattern, inert only because it sits inside single quotes, and no page says whether the portal's checker understands quoting. That is an inference, and rewording the text is a cheap way to remove it.

Policy points a reviewer might raise, all inferred from the [Software Directory Policy](https://support.claude.com/en/articles/13145358-anthropic-software-directory-policy) rather than from any rule that names Lanes:

- The policy says software "must not direct Claude to pull behavioral instructions from external sources". The `SessionStart` line tells Claude to follow a channel's own instructions and to read settings from a setup note in the person's notes. The channel instructions come from Lanes itself and the user pastes them in, so this reads as configuration rather than outside instructions, but the README should say so plainly.
- It also says software must not "query or extract data from Claude's memory" and must not "persistently store conversation content to build user profiles or change Claude's behavior across sessions". The setup record falls back to memory, and lanes such as Home and Media learn from what the person says. Describing exactly what is stored, where, and that the person can see and edit it, belongs in the plugin README and the data handling answers.
- Lanes that touch money or purchases (Money, Shopping, the Home lane's grocery cart, which is filled only when asked in words and never checked out) are read-only or confirm first, which keeps them clear of the "moves money autonomously" prohibition. Saying that in the README is worth a sentence.

## Not found or uncertain

- **What claude.ai Discover search matches on.** No page lists the fields, ranking or how directory plugins are ordered. Whether `keywords` feeds directory search is not documented.
- **Whether a plugin README at the repository root would be accepted.** The checklist asks for one in the plugin folder; the local validator says it fell back to the root README. Adding `plugin/README.md` avoids the question.
- **Whether the portal's command check reads quoting**, and so whether `[lanes:...]` in the hook text could be taken for a wildcard.
- **Whether `lanes` is already taken** by another organisation's listing, or would be held as a generic name. Only the portal's **Validate** shows this.
- **Whether a privacy policy is required.** The policy asks for one when software "collects user data or connects to a remote service". The plugin ships no MCP server, but several skills rely on the Lanes hub connector, which a person runs for themselves. It is unclear whether a reviewer counts that. If the hub is ever offered as a hosted service, it would also need its own connector submission.
- **The test account and three example prompts** that the policy lists. The submission pages don't show where in the form these go.
- **Whether directory listings reach the community marketplace**, and on what schedule, beyond the community README's own description.
- **Whether organisation-level Add marketplace accepts an arbitrary public GitHub repository**, as opposed to Anthropic's catalogs.
- **How Duet fits the platform tables.** Duet isn't named on the platform support page, so what it loads comes from this repository's own probe, not from Anthropic's documentation.
- **Review time.** Documented as not fixed.
