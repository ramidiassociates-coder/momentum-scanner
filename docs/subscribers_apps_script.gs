/**
 * Aasha Signals: private sign-up list in your own Google Sheet.
 *
 * Setup (once):
 * 1. Create a new Google Sheet (keep it private). Name the first tab "Subscribers".
 *    Row 1 headers: time | action | name | email | phone
 * 2. Extensions > Apps Script. Delete the sample code, paste this whole file, and change KEY below
 *    to any long random text. Save.
 * 3. Deploy > New deployment > type "Web app". Execute as: Me. Who has access: Anyone.
 *    Copy the web-app URL (ends with /exec). Only someone with KEY can read or add rows.
 * 4. Put the URL and KEY in GitHub secrets and Streamlit secrets as SUBSCRIBERS_URL / SUBSCRIBERS_KEY.
 *
 * Updating (e.g. for paper trading): paste the new code over the old, keep your KEY line, Save, then
 * Deploy > Manage deployments > pencil icon > Version: "New version" > Deploy. The URL stays the same.
 * Paper-trading portfolios go to a tab named "Paper" (created automatically).
 */
var KEY = 'CHANGE-ME-to-a-long-random-text';

function sheet_() {
  return SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Subscribers');
}

function json_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

function users_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName('Users');
  if (!sh) { sh = ss.insertSheet('Users'); sh.appendRow(['time', 'name', 'email', 'phone', 'device']); }
  return sh;
}

function alerts_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName('Alerts');
  if (!sh) { sh = ss.insertSheet('Alerts'); sh.appendRow(['id', 'email', 'ticker', 'cond', 'price', 'created', 'status']); }
  return sh;
}

function paper_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName('Paper');
  if (!sh) { sh = ss.insertSheet('Paper'); sh.appendRow(['user', 'updated', 'data']); }
  return sh;
}

function paperRow_(sh, user) {
  var col = sh.getRange(1, 1, Math.max(sh.getLastRow(), 1), 1).getValues();
  for (var i = 1; i < col.length; i++) if (col[i][0] === user) return i + 1;
  return 0;
}

function doPost(e) {
  var d = JSON.parse(e.postData.contents || '{}');
  if (d.key !== KEY) return json_({ok: false, error: 'bad key'});
  if (d.action === 'register') {   // app sign-in: counts users; does NOT subscribe them to e-mail
    var email0 = String(d.email || '').trim().toLowerCase();
    if (!email0 || email0.indexOf('@') < 1) return json_({ok: false, error: 'bad email'});
    users_().appendRow([d.time || new Date().toISOString(), String(d.name || '').slice(0, 80), email0,
                        "'" + String(d.phone || '').slice(0, 20), String(d.device || '').slice(0, 20)]);
    return json_({ok: true});
  }
  if (d.action === 'alert_add') {
    var em = String(d.email || '').trim().toLowerCase(), tk = String(d.ticker || '').toUpperCase().slice(0, 30);
    var px = Number(d.price), cond = d.cond === 'below' ? 'below' : 'above';
    if (!em || em.indexOf('@') < 1 || !tk || !(px > 0)) return json_({ok: false, error: 'bad alert'});
    var id = Utilities.getUuid().slice(0, 8);
    alerts_().appendRow([id, em, tk, cond, px, new Date().toISOString(), 'active']);
    return json_({ok: true, id: id});
  }
  if (d.action === 'alert_set') {   // status: done / deleted
    var sha = alerts_(), vals = sha.getDataRange().getValues();
    for (var i = 1; i < vals.length; i++) {
      if (vals[i][0] === d.id && (!d.email || vals[i][1] === String(d.email).toLowerCase())) {
        sha.getRange(i + 1, 7).setValue(String(d.status || 'done')); return json_({ok: true});
      }
    }
    return json_({ok: false, error: 'not found'});
  }
  if (d.action === 'pt_save') {
    var user = String(d.user || '');
    var data = String(d.data || '');
    if (!/^[0-9a-f]{32}$/.test(user) || data.length > 45000) return json_({ok: false, error: 'bad data'});
    var lock = LockService.getScriptLock(); lock.waitLock(20000);
    try {
      var sh = paper_(), row = paperRow_(sh, user), now = new Date().toISOString();
      if (row) sh.getRange(row, 2, 1, 2).setValues([[now, data]]);
      else sh.appendRow([user, now, data]);
    } finally { lock.releaseLock(); }
    return json_({ok: true});
  }
  var email = String(d.email || '').trim().toLowerCase();
  if (!email || email.indexOf('@') < 1) return json_({ok: false, error: 'bad email'});
  var action = d.action === 'unsubscribe' ? 'unsubscribe' : 'subscribe';
  sheet_().appendRow([d.time || new Date().toISOString(), action, String(d.name || '').slice(0, 80), email,
                      "'" + String(d.phone || '').slice(0, 20)]);
  return json_({ok: true});
}

function doGet(e) {
  if (!e.parameter || e.parameter.key !== KEY) return json_({ok: false, error: 'bad key'});
  if (e.parameter.action === 'version') return json_({ok: true, v: 3});
  if (e.parameter.action === 'users') {   // how many people use the app
    var rows = users_().getDataRange().getValues().slice(1), seen = {};
    rows.forEach(function (r) { if (r[2]) seen[String(r[2]).toLowerCase()] = 1; });
    return json_({ok: true, users: Object.keys(seen).length, signins: rows.length});
  }
  if (e.parameter.action === 'pt_all') {   // leaderboard: every portfolio (the app shows first names only)
    var rowsP = paper_().getDataRange().getValues().slice(1);
    return json_({ok: true, portfolios: rowsP.map(function (r) { return String(r[2] || ''); })});
  }
  if (e.parameter.action === 'alerts') {   // active alerts; with email = only that person's
    var only = String(e.parameter.email || '').toLowerCase();
    var rowsA = alerts_().getDataRange().getValues().slice(1).filter(function (r) {
      return r[6] === 'active' && (!only || r[1] === only); });
    return json_({ok: true, alerts: rowsA.map(function (r) {
      return {id: r[0], email: r[1], ticker: r[2], cond: r[3], price: r[4], created: r[5]}; })});
  }
  if (e.parameter.action === 'pt_get') {
    var sh = paper_(), row = paperRow_(sh, String(e.parameter.user || ''));
    return json_({ok: true, data: row ? sh.getRange(row, 3).getValue() : ''});
  }
  var rows = sheet_().getDataRange().getValues().slice(1);
  var latest = {};  // the latest action per e-mail wins
  rows.forEach(function (r) {
    var email = String(r[3] || '').trim().toLowerCase();
    if (!email) return;
    var prev = latest[email] || {};
    latest[email] = {action: r[1], name: r[2] || prev.name || '', email: email, phone: String(r[4] || prev.phone || '')};
  });
  var subs = Object.keys(latest).map(function (k) { return latest[k]; })
    .filter(function (s) { return s.action === 'subscribe'; })
    .map(function (s) { return {name: s.name, email: s.email}; });
  return json_({ok: true, subscribers: subs});
}
