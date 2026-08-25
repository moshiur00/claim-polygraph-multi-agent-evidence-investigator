# Security Policy

## Reporting a vulnerability

Please do not open a public issue containing credentials, private evidence, or
an exploitable vulnerability. Contact the repository owner privately through
the contact method on the GitHub profile and include the affected component,
reproduction conditions, and potential impact.

## Secrets

The repository must contain placeholders only. Local API credentials belong in
`.env`, which is ignored by Git. If a real provider key is ever committed or
displayed in a public artifact, revoke it at the provider immediately, create a
replacement, remove it from the current tree, and review Git history before
considering the incident closed.

## Scope boundary

Claim Polygraph NG is currently a bounded, single-host portfolio system. It is
not approved for public multi-tenant deployment. Reviewer identity fields are
audit metadata rather than cryptographic authentication. Add authenticated,
role-based access and complete a deployment threat review before exposing the
service to untrusted users.

Retrieved web content is untrusted data. It must not authorize tools, change
system policy, bypass evidence eligibility, or trigger publication. Restricted
or private content must not be fetched by bypassing access controls.
