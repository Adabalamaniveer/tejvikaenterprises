/**
 * Tejvika – add every website order to this Google Sheet.
 *
 * Setup (once):
 * 1. Open the Google Sheet → Extensions → Apps Script. Delete what's there and paste this whole file.
 * 2. Replace PASTE-YOUR-SECRET-HERE below with the same secret you put in Render as GOOGLE_SHEET_SECRET.
 * 3. Deploy → New deployment → type "Web app" → Execute as: Me, Who has access: Anyone → Deploy → allow access.
 * 4. Copy the Web app URL (ends in /exec) into Render as GOOGLE_SHEET_URL.
 */
const SECRET = 'PASTE-YOUR-SECRET-HERE';

function doPost(e) {
  const data = JSON.parse(e.postData.contents);
  if (data.secret !== SECRET) {
    return ContentService.createTextOutput('wrong secret');
  }
  const book = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = book.getSheetByName('Orders') || book.insertSheet('Orders');
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(data.headers);
    sheet.getRange(1, 1, 1, data.headers.length).setFontWeight('bold');
    sheet.setFrozenRows(1);
  }
  sheet.appendRow(data.row);
  return ContentService.createTextOutput('ok');
}
