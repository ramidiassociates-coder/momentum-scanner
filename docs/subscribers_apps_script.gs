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
 */
var KEY = 'CHANGE-ME-to-a-long-random-text';

function sheet_() {
  return SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Subscribers');
}

function json_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  var d = JSON.parse(e.postData.contents || '{}');
  if (d.key !== KEY) return json_({ok: false, error: 'bad key'});
  var email = String(d.email || '').trim().toLowerCase();
  if (!email || email.indexOf('@') < 1) return json_({ok: false, error: 'bad email'});
  var action = d.action === 'unsubscribe' ? 'unsubscribe' : 'subscribe';
  sheet_().appendRow([d.time || new Date().toISOString(), action, String(d.name || '').slice(0, 80), email,
                      "'" + String(d.phone || '').slice(0, 20)]);
  return json_({ok: true});
}

function doGet(e) {
  if (!e.parameter || e.parameter.key !== KEY) return json_({ok: false, error: 'bad key'});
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
