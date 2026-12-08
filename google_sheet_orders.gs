/**
 * Tejvika – add every website order to this Google Sheet.
 *
 * Works with your own tracker layout: it finds the heading row (the row containing "Order ID"), writes each value
 * under the column with the matching title, uses the first empty row of the table, picks the right option in
 * dropdown columns (Payment Status, Order Status) and never overwrites cells that contain a formula.
 * On a blank tab it creates simple headings itself.
 *
 * Setup (once):
 * 1. Open the Google Sheet → Extensions → Apps Script. Delete what's there and paste this whole file.
 * 2. Replace PASTE-YOUR-SECRET-HERE below with the same secret you put in Render as GOOGLE_SHEET_SECRET.
 * 3. Deploy → New deployment → type "Web app" → Execute as: Me, Who has access: Anyone → Deploy → allow access.
 * 4. Copy the Web app URL (ends in /exec) into Render as GOOGLE_SHEET_URL.
 * After editing this script later: Deploy → Manage deployments → ✏️ → Version: New version → Deploy (keeps the URL).
 */
const SECRET = 'PASTE-YOUR-SECRET-HERE';
const SHEET_NAME = 'Orders';

// Website field → column titles it may appear under (compared ignoring capitals, spaces and punctuation).
const COLUMNS = {
  'Order ID': ['Order ID', 'Order No', 'Order Number'],
  'Order Date': ['Order Date', 'Date'],
  'Customer Name': ['Customer Name', 'Customer', 'Name'],
  'Phone Number': ['Phone Number', 'Phone', 'Mobile', 'Mobile Number'],
  'Email Address': ['Email Address', 'Email'],
  'Shipping Address': ['Shipping Address', 'Address', 'Delivery Address'],
  'City': ['City'],
  'Pincode': ['Pincode', 'Pin Code', 'PIN', 'Postal Code'],
  'Product / Item Name': ['Product / Item Name', 'Product', 'Products', 'Item Name', 'Items'],
  'Variant / SKU': ['Variant / SKU', 'Variant', 'SKU', 'Net Weight'],
  'Quantity': ['Quantity', 'Qty'],
  'Unit Price': ['Unit Price', 'Price'],
  'Subtotal': ['Subtotal'],
  'Shipping Fee': ['Shipping Fee', 'Shipping', 'Delivery', 'Delivery Charge'],
  'Discount': ['Discount'],
  'Total Amount': ['Total Amount', 'Total', 'Amount'],
  'Payment Method': ['Payment Method', 'Payment Mode'],
  'Payment Status': ['Payment Status'],
  'Order Status': ['Order Status', 'Status'],
  'Notes': ['Notes', 'Remarks', 'Order Notes'],
};

// In dropdown columns, the website's value → words an option may start with (first match wins).
const DROPDOWN_CHOICES = {
  'Payment Status': { 'Paid': ['paid', 'received', 'completed', 'success'], 'Unpaid': ['unpaid', 'pending', 'cod', 'cash', 'due'] },
  'Order Status': { 'New': ['pending', 'new', 'placed', 'received', 'processing'] },
};

function doPost(e) {
  const data = JSON.parse(e.postData.contents);
  if (data.secret !== SECRET) {
    return ContentService.createTextOutput('wrong secret');
  }
  const book = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = book.getSheetByName(SHEET_NAME) || book.insertSheet(SHEET_NAME);
  let table = findTable(sheet);
  if (!table) {
    sheet.getRange(1, 1, 1, data.headers.length).setValues([data.headers]).setFontWeight('bold');
    sheet.setFrozenRows(1);
    table = findTable(sheet);
  }
  const row = firstEmptyRow(sheet, table);
  Object.keys(table.columns).forEach(function (field) {
    if (!(field in data.fields)) return;
    const cell = sheet.getRange(row, table.columns[field]);
    if (cell.getFormula()) return;
    let value = data.fields[field];
    if (DROPDOWN_CHOICES[field]) {
      value = dropdownChoice(cell, (DROPDOWN_CHOICES[field][value] || []), value);
      if (value === null) return;
    }
    cell.setValue(value);
  });
  return ContentService.createTextOutput('ok');
}

function key(text) {
  return String(text).toLowerCase().replace(/[^a-z0-9]/g, '');
}

/** The heading row (the first row with an "Order ID" column) and which column holds each field. */
function findTable(sheet) {
  const lastRow = Math.min(sheet.getLastRow(), 30), lastCol = sheet.getLastColumn();
  if (lastRow < 1 || lastCol < 1) return null;
  const values = sheet.getRange(1, 1, lastRow, lastCol).getDisplayValues();
  for (let r = 0; r < values.length; r++) {
    const titles = values[r].map(key);
    const columns = {};
    Object.keys(COLUMNS).forEach(function (field) {
      for (const title of COLUMNS[field]) {
        const c = titles.indexOf(key(title));
        if (c !== -1 && Object.values(columns).indexOf(c + 1) === -1) { columns[field] = c + 1; break; }
      }
    });
    if (columns['Order ID']) return { headerRow: r + 1, columns: columns };
  }
  return null;
}

/** First row under the headings whose Order ID cell is empty. */
function firstEmptyRow(sheet, table) {
  const last = Math.max(sheet.getLastRow(), table.headerRow);
  if (last > table.headerRow) {
    const ids = sheet.getRange(table.headerRow + 1, table.columns['Order ID'], last - table.headerRow, 1).getDisplayValues();
    for (let i = 0; i < ids.length; i++) {
      if (ids[i][0] === '') return table.headerRow + 1 + i;
    }
  }
  return last + 1;
}

/** For a dropdown cell, the matching option (or null to leave it empty); for a normal cell, the value as is. */
function dropdownChoice(cell, words, value) {
  const rule = cell.getDataValidation();
  if (!rule) return value;
  const type = rule.getCriteriaType(), criteria = rule.getCriteriaValues();
  let options;
  if (type === SpreadsheetApp.DataValidationCriteria.VALUE_IN_LIST) {
    options = criteria[0];
  } else if (type === SpreadsheetApp.DataValidationCriteria.VALUE_IN_RANGE) {
    options = criteria[0].getDisplayValues().flat().filter(String);
  } else {
    return value;
  }
  const exact = options.find(function (option) { return key(option) === key(value); });
  if (exact) return exact;
  for (const word of words) {
    const match = options.find(function (option) { return String(option).trim().toLowerCase().indexOf(word) === 0; });
    if (match) return match;
  }
  return null;
}
