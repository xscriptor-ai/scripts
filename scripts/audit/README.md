<h1>Permissions</h1>

<p>Tools to normalize and audit agent permissions across the collection.</p>

<h2>Policy</h2>

<ul>
  <li><strong>Safe work is allowed</strong>: <code>edit: allow</code> and <code>bash: {"*": allow, ...}</code>.</li>
  <li><strong>Permission is asked only for danger</strong>: deletion and destructive commands (<code>rm</code>, <code>dd</code>, <code>mkfs</code>, <code>git reset --hard</code>, <code>sudo</code>, <code>docker rm</code>, <code>kubectl delete</code>, ...) carry explicit <code>"&lt;pattern&gt;": ask</code> rules.</li>
  <li><strong>Workspace confinement</strong>: <code>external_directory: {"*": ask}</code> makes anything outside the project ask.</li>
  <li><strong>Intentional locks preserved</strong>: <code>bash: deny</code> / <code>"*": deny</code> read-only auditors are left untouched (they never prompt).</li>
</ul>

<h2>Normalize</h2>

<p>Applies the policy to every OpenCode agent file. Idempotent, with a dry-run mode. Root defaults to sibling checkouts (<code>../agents</code>, <code>../environments</code>, <code>../skills</code>, <code>../research</code>).</p>

<pre><code>./audit/normalize-permissions.py --dry-run
./audit/normalize-permissions.py
./audit/normalize-permissions.py ../agents ../environments</code></pre>

<h2>Audit</h2>

<pre><code>./audit/check-permissions.sh
./audit/check-permissions.sh --agents ../agents/agents
./audit/check-permissions.sh --risk-only</code></pre>

<p>The agents repo is auto-detected as a sibling checkout (<code>../agents/agents</code>), or set <code>XSCRIPTOR_AGENTS_DIR</code>.</p>

<h3>Checks</h3>

<ul>
  <li><strong>High risk</strong> — broad <code>bash: allow</code> with no destructive <code>ask</code> rules.</li>
  <li><strong>Warning</strong> — missing <code>external_directory</code> (workspace not confined).</li>
  <li><strong>Configuration issues</strong> — missing description or missing color.</li>
  <li><strong>Ignored</strong> — read-only agents (<code>bash: deny</code> / <code>"*": deny</code>) are intentional.</li>
</ul>
