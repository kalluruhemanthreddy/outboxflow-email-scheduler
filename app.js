const VIEW_META = {
  overview: ["Overview", "Real-time bulk email scheduler & Slack alerts"],
  compose: ["New Bulk Campaign", "Upload a CSV or paste recipients to schedule personalized emails"],
  scheduled: ["Scheduled Queue", "Pending emails waiting for their staggered send window"],
  sent: ["Sent & Failed Logs", "Delivery audit trail across all campaigns"],
  slack: ["Slack Integration", "Receive real-time Block Kit notifications in your Slack channel"],
};

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 3600);
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatLocalTime(isoStr) {
  if (!isoStr) return "—";
  const d = new Date(isoStr);
  return isNaN(d.getTime()) ? isoStr : d.toLocaleString();
}

function statusBadge(status) {
  const map = {
    completed: "badge-green",
    sent: "badge-green",
    running: "badge-indigo",
    scheduled: "badge-indigo",
    sending: "badge-amber",
    paused: "badge-amber",
    failed: "badge-red",
    cancelled: "badge-neutral",
  };
  const cls = map[status] || "badge-neutral";
  return `<span class="status-badge ${cls}">${escapeHtml(status)}</span>`;
}

function switchView(viewName) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });
  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${viewName}`);
  });
  const [title, sub] = VIEW_META[viewName] || ["Dashboard", ""];
  document.getElementById("view-title").textContent = title;
  document.getElementById("view-subtitle").textContent = sub;

  if (viewName === "scheduled") loadScheduledEmails();
  if (viewName === "sent") loadSentEmails();
  if (viewName === "slack") {
    loadSlackConfig();
    loadSlackLogs();
  }
}

document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => switchView(btn.dataset.view));
});

async function loadSystemStatus() {
  const res = await fetch("/api/me");
  if (!res.ok) return;
  const data = await res.json();
  const smtpBadge = document.getElementById("smtp-badge");
  if (data.system.smtp_configured) {
    smtpBadge.textContent = "SMTP: Live Delivery";
    smtpBadge.className = "status-badge badge-green";
  } else {
    smtpBadge.textContent = "SMTP: Dry-Run Mode";
    smtpBadge.className = "status-badge badge-amber";
  }

  const slackBadge = document.getElementById("slack-badge");
  if (data.user.slack_connected) {
    slackBadge.textContent = "Slack: Connected";
    slackBadge.className = "status-badge badge-green";
  } else {
    slackBadge.textContent = "Slack: Not Connected";
    slackBadge.className = "status-badge badge-neutral";
  }
}

async function loadStats() {
  const res = await fetch("/api/stats");
  if (!res.ok) return;
  const s = await res.json();
  document.getElementById("kpi-campaigns").textContent = s.total_campaigns;
  document.getElementById("kpi-scheduled").textContent = s.scheduled_emails;
  document.getElementById("kpi-sent").textContent = s.sent_emails;
  document.getElementById("kpi-failed").textContent = s.failed_emails;
  document.getElementById("kpi-rate").textContent = `${s.delivery_rate}%`;
  document.getElementById("kpi-slack").textContent = s.slack_alerts_sent;
}

async function loadCampaigns() {
  const res = await fetch("/api/campaigns");
  if (!res.ok) return;
  const { campaigns } = await res.json();
  const tbody = document.getElementById("campaigns-tbody");
  if (!campaigns.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">No campaigns yet. Click "+ Schedule Campaign" to create your first bulk send.</td></tr>`;
    return;
  }

  tbody.innerHTML = campaigns
    .map((c) => {
      const actions = [];
      if (c.status === "scheduled" || c.status === "running") {
        actions.push(`<button class="btn btn-secondary btn-sm" onclick="campaignAction(${c.id}, 'pause')">Pause</button>`);
        actions.push(`<button class="btn btn-danger btn-sm" onclick="campaignAction(${c.id}, 'cancel')">Cancel</button>`);
      } else if (c.status === "paused") {
        actions.push(`<button class="btn btn-primary btn-sm" onclick="campaignAction(${c.id}, 'resume')">Resume</button>`);
      }
      if (c.failed_count > 0) {
        actions.push(`<button class="btn btn-secondary btn-sm" onclick="campaignAction(${c.id}, 'retry-failed')">Retry Failed</button>`);
      }
      actions.push(`<button class="btn btn-ghost btn-sm" onclick="deleteCampaign(${c.id})">Delete</button>`);

      return `
        <tr>
          <td><strong>${escapeHtml(c.name)}</strong><div class="hint">${formatLocalTime(c.scheduled_at)}</div></td>
          <td>${escapeHtml(c.subject)}</td>
          <td>${c.sent_count} / ${c.total_recipients} sent${c.failed_count ? ` <span class="text-red">(${c.failed_count} failed)</span>` : ""}</td>
          <td>${c.delay_seconds}s • ${c.hourly_limit}/hr</td>
          <td>${statusBadge(c.status)}</td>
          <td><div class="action-row">${actions.join("")}</div></td>
        </tr>
      `;
    })
    .join("");
}

async function campaignAction(id, action) {
  const res = await fetch(`/api/campaigns/${id}/${action}`, { method: "POST" });
  if (res.ok) {
    showToast(`Campaign ${action.replace("-", " ")}d.`);
    refreshAll();
  } else {
    showToast("Action failed.");
  }
}

async function deleteCampaign(id) {
  if (!confirm("Delete this campaign and its email logs?")) return;
  const res = await fetch(`/api/campaigns/${id}`, { method: "DELETE" });
  if (res.ok) {
    showToast("Campaign deleted.");
    refreshAll();
  }
}

async function loadScheduledEmails() {
  const res = await fetch("/api/emails?status=scheduled");
  if (!res.ok) return;
  const { emails } = await res.json();
  const tbody = document.getElementById("scheduled-tbody");
  if (!emails.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-cell">No pending scheduled emails.</td></tr>`;
    return;
  }
  tbody.innerHTML = emails
    .map(
      (e) => `
      <tr>
        <td>${escapeHtml(e.recipient_email)}<div class="hint">${escapeHtml(e.recipient_name)}</div></td>
        <td>${escapeHtml(e.campaign_name)}</td>
        <td>${escapeHtml(e.rendered_subject)}</td>
        <td>${formatLocalTime(e.scheduled_for)}</td>
        <td>${statusBadge(e.status)}</td>
      </tr>
    `
    )
    .join("");
}

async function loadSentEmails() {
  const filter = document.getElementById("email-status-filter").value;
  const res = await fetch(`/api/emails?status=${encodeURIComponent(filter)}`);
  if (!res.ok) return;
  const { emails } = await res.json();
  const tbody = document.getElementById("sent-tbody");
  if (!emails.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">No matching email logs.</td></tr>`;
    return;
  }
  tbody.innerHTML = emails
    .map(
      (e) => `
      <tr>
        <td>${escapeHtml(e.recipient_email)}</td>
        <td>${escapeHtml(e.campaign_name)}</td>
        <td>${escapeHtml(e.rendered_subject)}</td>
        <td><span class="status-badge badge-neutral">${escapeHtml(e.delivery_mode)}</span></td>
        <td>${formatLocalTime(e.sent_at || e.scheduled_for)}</td>
        <td>${statusBadge(e.status)}${e.error_message ? `<div class="hint text-red">${escapeHtml(e.error_message)}</div>` : ""}</td>
      </tr>
    `
    )
    .join("");
}

document.getElementById("campaign-form").addEventListener("submit", async (evt) => {
  evt.preventDefault();
  const btn = document.getElementById("submit-campaign-btn");
  btn.disabled = true;
  btn.textContent = "Scheduling...";

  const fd = new FormData();
  fd.append("name", document.getElementById("camp-name").value.trim());
  fd.append("sender_name", document.getElementById("camp-sender").value.trim());
  fd.append("subject", document.getElementById("camp-subject").value.trim());
  fd.append("body", document.getElementById("camp-body").value.trim());
  fd.append("recipients_text", document.getElementById("camp-recipients").value.trim());
  fd.append("delay_seconds", document.getElementById("camp-delay").value);
  fd.append("hourly_limit", document.getElementById("camp-limit").value);

  const sendNow = document.getElementById("camp-send-now").checked;
  fd.append("send_now", sendNow ? "true" : "false");
  if (!sendNow) {
    const localVal = document.getElementById("camp-start").value;
    if (localVal) {
      fd.append("scheduled_at", new Date(localVal).toISOString());
    }
  }

  const csvInput = document.getElementById("camp-csv");
  if (csvInput.files && csvInput.files[0]) {
    fd.append("csv_file", csvInput.files[0]);
  }

  try {
    const res = await fetch("/api/campaigns", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) {
      showToast(data.error || "Failed to schedule campaign.");
    } else {
      showToast(`Scheduled ${data.scheduled_count} email(s) successfully!`);
      document.getElementById("campaign-form").reset();
      document.getElementById("camp-send-now").checked = true;
      switchView("overview");
      refreshAll();
    }
  } catch (err) {
    showToast("Network error scheduling campaign.");
  } finally {
    btn.disabled = false;
    btn.textContent = "Schedule Bulk Campaign";
  }
});

async function loadSlackConfig() {
  const res = await fetch("/api/slack/config");
  if (!res.ok) return;
  const cfg = await res.json();
  if (cfg.webhook_configured) {
    document.getElementById("slack-webhook-hint").textContent = `Configured: ${cfg.webhook_masked}`;
  }
  document.getElementById("slack-channel").value = cfg.slack_channel || "";
  document.getElementById("notify-scheduled").checked = cfg.notify_scheduled;
  document.getElementById("notify-completed").checked = cfg.notify_completed;
  document.getElementById("notify-failed").checked = cfg.notify_failed;
}

document.getElementById("slack-form").addEventListener("submit", async (evt) => {
  evt.preventDefault();
  const payload = {
    slack_channel: document.getElementById("slack-channel").value.trim(),
    notify_scheduled: document.getElementById("notify-scheduled").checked,
    notify_completed: document.getElementById("notify-completed").checked,
    notify_failed: document.getElementById("notify-failed").checked,
  };
  const webhook = document.getElementById("slack-webhook").value.trim();
  if (webhook) payload.slack_webhook_url = webhook;
  const botToken = document.getElementById("slack-bot-token").value.trim();
  if (botToken) payload.slack_bot_token = botToken;

  const res = await fetch("/api/slack/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (res.ok) {
    showToast("Slack settings saved!");
    document.getElementById("slack-webhook").value = "";
    document.getElementById("slack-bot-token").value = "";
    loadSystemStatus();
    loadSlackConfig();
  } else {
    showToast(data.error || "Failed to save Slack settings.");
  }
});

document.getElementById("test-slack-btn").addEventListener("click", async () => {
  const res = await fetch("/api/slack/test", { method: "POST" });
  const data = await res.json();
  if (res.ok) {
    showToast(data.message || "Test message sent to Slack!");
    loadSlackLogs();
    loadStats();
  } else {
    showToast(data.error || "Slack test failed.");
  }
});

async function loadSlackLogs() {
  const res = await fetch("/api/slack/logs");
  if (!res.ok) return;
  const { logs } = await res.json();
  const tbody = document.getElementById("slack-logs-tbody");
  if (!logs.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty-cell">No Slack alerts logged yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = logs
    .map(
      (l) => `
      <tr>
        <td>${escapeHtml(l.event_type)}</td>
        <td>${escapeHtml(l.message_summary)}</td>
        <td>${l.success ? statusBadge("sent") : statusBadge("failed")}</td>
        <td>${formatLocalTime(l.created_at)}</td>
      </tr>
    `
    )
    .join("");
}

function refreshAll() {
  loadSystemStatus();
  loadStats();
  loadCampaigns();
  loadScheduledEmails();
  loadSentEmails();
}

refreshAll();
setInterval(() => {
  loadStats();
  loadCampaigns();
}, 6000);
