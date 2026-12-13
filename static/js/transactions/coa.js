/**
 * Certificate of Analysis (COA) — FP / RM / PM
 * Auto-populates mapped fields from Masters (MstProd, MstItem, MstTest, MstProdItemTest)
 * and Transactions (TrnBatchDtl, TrnInwHed, TrnInwDtl2).
 */
(function () {
  'use strict';

  function readJsonScript(id) {
    var el = document.getElementById(id);
    if (!el || !el.textContent) return null;
    try { return JSON.parse(el.textContent); } catch (e) { return null; }
  }

  function esc(s) {
    var d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  }

  window.initPage_coa = function initPage_coa() {
    var form = document.getElementById('coaForm');
    if (!form) return;

    var urls = readJsonScript('coaAjaxUrls') || {};
    var coaType = document.getElementById('coaType');
    var reportNo = document.getElementById('coaReportNo');
    var reportDt = document.getElementById('coaReportDt');
    var receiptDt = document.getElementById('coaReceiptDt');
    var specRef = document.getElementById('coaSpecRef');

    var fpSourceWrap = document.getElementById('coaFpSourceWrap');
    var rmPmSourceWrap = document.getElementById('coaRmPmSourceWrap');
    var fpBatchLookup = document.getElementById('coaFpBatchLookup');
    var inwBatchLookup = document.getElementById('coaInwBatchLookup');

    var customerSel = document.getElementById('coaCustomer');
    var productSel = document.getElementById('coaProduct');
    var itemSel = document.getElementById('coaItem');
    var supplierSel = document.getElementById('coaSupplier');

    var batchLineHidden = document.getElementById('coaBatchLineId');
    var inwardHidden = document.getElementById('coaInwardId');
    var inwardBatchHidden = document.getElementById('coaInwardBatchId');

    var batchNoInp = document.getElementById('coaBatchNo');
    var batchSizeInp = document.getElementById('coaBatchSize');
    var qtyRecdInp = document.getElementById('coaQtyReceived');
    var mfgDtInp = document.getElementById('coaMfgDt');
    var expDtInp = document.getElementById('coaExpDt');
    var sampledQtyInp = document.getElementById('coaSampledQty');
    var manufacturerInp = document.getElementById('coaManufacturer');
    var licenseNoInp = document.getElementById('coaLicenseNo');
    var grnNoInp = document.getElementById('coaGrnNo');
    var grnDtInp = document.getElementById('coaGrnDt');
    var challanNoInp = document.getElementById('coaChallanNo');
    var challanDtInp = document.getElementById('coaChallanDt');

    var testBody = document.getElementById('coaTestBody');
    var assayBody = document.getElementById('coaAssayBody');
    var testLinesJson = document.getElementById('coaTestLinesJson');
    var assayLinesJson = document.getElementById('coaAssayLinesJson');

    var filterType = document.getElementById('coaFilterType');
    var filterSearch = document.getElementById('coaFilterSearch');
    var listBody = document.getElementById('coaListBody');
    var listCount = document.getElementById('coaListCount');

    var masterTests = [];
    var limitationsMap = {};
    var activeResultInput = null;
    var testRows = [];
    var assayRows = [];

    function setSelectVal(sel, val) {
      if (!sel) return;
      sel.value = val == null ? '' : String(val);
      try {
        if (window.jQuery && jQuery(sel).data('select2')) {
          jQuery(sel).val(sel.value).trigger('change.select2');
        }
      } catch (e) { /* ignore */ }
    }

    function serializeGrids() {
      if (testLinesJson) testLinesJson.value = JSON.stringify(testRows);
      if (assayLinesJson) assayLinesJson.value = JSON.stringify(assayRows);
    }

    function renderTests() {
      if (!testBody) return;
      testBody.innerHTML = '';
      if (!testRows.length) {
        testBody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#64748b;padding:12px;">Click "Add Test Row" or select a Product/Item with configured tests.</td></tr>';
        serializeGrids();
        return;
      }
      testRows.forEach(function (r, idx) {
        var tr = document.createElement('tr');
        var testOpts = '<option value="">— Custom / Select Test —</option>';
        masterTests.forEach(function (mt) {
          var selAttr = String(mt.test_id) === String(r.test_id || '') ? ' selected' : '';
          testOpts += '<option value="' + mt.test_id + '"' + selAttr + '>' + esc(mt.test_name) + '</option>';
        });
        tr.innerHTML =
          '<td><input type="number" class="cu-input coa-t-sr" min="1" value="' + esc(r.sr_no || (idx + 1)) + '"></td>' +
          '<td>' +
            '<select class="cu-select coa-t-sel" style="margin-bottom:4px;">' + testOpts + '</select>' +
            '<input type="text" class="cu-input coa-t-name" placeholder="Test name" value="' + esc(r.test_name || '') + '">' +
          '</td>' +
          '<td><input type="text" class="cu-input coa-t-res" placeholder="Observed result" value="' + esc(r.result || '') + '"></td>' +
          '<td><input type="text" class="cu-input coa-t-spec" placeholder="Specification / Limit (auto-filled from Master)" value="' + esc(r.specification || '') + '"></td>' +
          '<td style="text-align:center;"><button type="button" class="btn-del-row coa-t-del" title="Remove"><i class="bi bi-x"></i></button></td>';

        tr.querySelector('.coa-t-sr').addEventListener('input', function () {
          r.sr_no = parseInt(this.value, 10) || (idx + 1);
          serializeGrids();
        });
        tr.querySelector('.coa-t-sel').addEventListener('change', function () {
          r.test_id = this.value || '';
          var optText = this.options[this.selectedIndex] ? this.options[this.selectedIndex].text : '';
          if (r.test_id && optText) {
            r.test_name = optText;
            tr.querySelector('.coa-t-name').value = optText;
            if (limitationsMap[String(r.test_id)]) {
              r.specification = limitationsMap[String(r.test_id)];
              tr.querySelector('.coa-t-spec').value = r.specification;
            }
          }
          serializeGrids();
        });
        tr.querySelector('.coa-t-name').addEventListener('input', function () {
          r.test_name = this.value;
          serializeGrids();
        });
        var resInp = tr.querySelector('.coa-t-res');
        resInp.addEventListener('focus', function () {
          activeResultInput = this;
        });
        resInp.addEventListener('input', function () {
          r.result = this.value;
          serializeGrids();
        });
        var specInp = tr.querySelector('.coa-t-spec');
        specInp.addEventListener('focus', function () {
          activeResultInput = this;
        });
        specInp.addEventListener('input', function () {
          r.specification = this.value;
          serializeGrids();
        });
        tr.querySelector('.coa-t-del').addEventListener('click', function () {
          testRows.splice(idx, 1);
          renderTests();
        });
        testBody.appendChild(tr);
      });
      serializeGrids();
    }

    function renderAssays() {
      if (!assayBody) return;
      assayBody.innerHTML = '';
      if (!assayRows.length) {
        assayBody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#64748b;padding:10px;">No assay ingredients added (optional).</td></tr>';
        serializeGrids();
        return;
      }
      assayRows.forEach(function (a, idx) {
        var tr = document.createElement('tr');
        tr.innerHTML =
          '<td><input type="text" class="cu-input coa-a-ing" value="' + esc(a.ingredient_name || '') + '"></td>' +
          '<td><input type="text" class="cu-input coa-a-lab" placeholder="e.g. 100 mg" value="' + esc(a.labeled_amount || '') + '"></td>' +
          '<td><input type="text" class="cu-input coa-a-obs" placeholder="e.g. 103.14 mg" value="' + esc(a.observed_amount || '') + '"></td>' +
          '<td><input type="text" class="cu-input coa-a-pct" placeholder="e.g. 103.14 %" value="' + esc(a.percent_labeled || '') + '"></td>' +
          '<td><input type="text" class="cu-input coa-a-lim" placeholder="e.g. 90.0% to 110.0%" value="' + esc(a.limit || '') + '"></td>' +
          '<td style="text-align:center;"><button type="button" class="btn-del-row coa-a-del" title="Remove"><i class="bi bi-x"></i></button></td>';
        tr.querySelector('.coa-a-ing').addEventListener('input', function () { a.ingredient_name = this.value; serializeGrids(); });
        tr.querySelector('.coa-a-lab').addEventListener('input', function () { a.labeled_amount = this.value; serializeGrids(); });
        tr.querySelector('.coa-a-obs').addEventListener('input', function () { a.observed_amount = this.value; serializeGrids(); });
        tr.querySelector('.coa-a-pct').addEventListener('input', function () { a.percent_labeled = this.value; serializeGrids(); });
        tr.querySelector('.coa-a-lim').addEventListener('input', function () { a.limit = this.value; serializeGrids(); });
        tr.querySelector('.coa-a-del').addEventListener('click', function () {
          assayRows.splice(idx, 1);
          renderAssays();
        });
        assayBody.appendChild(tr);
      });
      serializeGrids();
    }

    function applyTypeVisibility() {
      var t = coaType ? coaType.value : 'FP';
      if (fpSourceWrap) fpSourceWrap.style.display = t === 'FP' ? '' : 'none';
      if (rmPmSourceWrap) rmPmSourceWrap.style.display = t === 'FP' ? 'none' : '';
      document.querySelectorAll('.coa-fp-only').forEach(function (el) {
        el.style.display = t === 'FP' ? '' : 'none';
      });
      document.querySelectorAll('.coa-rmpm-only').forEach(function (el) {
        el.style.display = t === 'FP' ? 'none' : '';
      });
      document.querySelectorAll('.coa-rm-only').forEach(function (el) {
        el.style.display = t === 'RM' ? '' : 'none';
      });
      document.querySelectorAll('.coa-pm-only').forEach(function (el) {
        el.style.display = t === 'PM' ? '' : 'none';
      });

      var lblReceipt = document.getElementById('lblReceiptDt');
      var lblReport = document.getElementById('lblReportDt');
      var lblSampled = document.getElementById('lblSampledQty');
      var lblSpec = document.getElementById('lblSpecRef');
      var lblItem = document.getElementById('lblItemName');
      if (lblReceipt) lblReceipt.textContent = t === 'PM' ? 'Date of Sampling' : 'Date of Receipt';
      if (lblReport) lblReport.innerHTML = (t === 'PM' ? 'Date of Analysis' : 'Date of Report') + ' <span class="req">*</span>';
      if (lblSampled) lblSampled.textContent = t === 'PM' ? 'Qty. Spl / From' : (t === 'RM' ? 'Qty. Sampled' : 'Sampled Quantity');
      if (lblSpec) lblSpec.textContent = t === 'PM' ? 'PMS No.' : 'Specification Reference';
      if (lblItem) lblItem.innerHTML = (t === 'PM' ? 'Name of P.M.' : 'Item Name (RM)') + ' <span class="req">*</span>';
    }

    function loadSubjectOptions() {
      if (!urls.subjectOptions || !coaType) return Promise.resolve();
      return fetch(urls.subjectOptions + '?coa_type=' + encodeURIComponent(coaType.value), { credentials: 'same-origin' })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          masterTests = data.tests || [];
          limitationsMap = data.limitations_map || {};
          if (data.coa_type === 'FP' && fpBatchLookup) {
            fpBatchLookup.innerHTML = '<option value="">— Select allocated batch (optional) —</option>';
            (data.batches || []).forEach(function (b) {
              var opt = document.createElement('option');
              opt.value = String(b.batch_line_id);
              opt.textContent = b.label;
              fpBatchLookup.appendChild(opt);
            });
            if (batchLineHidden && batchLineHidden.value) fpBatchLookup.value = batchLineHidden.value;
          } else if (inwBatchLookup) {
            inwBatchLookup.innerHTML = '<option value="">— Select GRN batch (optional) —</option>';
            (data.inward_batches || []).forEach(function (b) {
              var opt = document.createElement('option');
              opt.value = String(b.inward_batch_id);
              opt.textContent = b.label;
              inwBatchLookup.appendChild(opt);
            });
            if (inwardBatchHidden && inwardBatchHidden.value) inwBatchLookup.value = inwardBatchHidden.value;
          }
          if (typeof initSearchableDropdowns === 'function') initSearchableDropdowns(form);
          renderTests();
        });
    }

    function refreshNextReportNo() {
      var isEdit = !!form.querySelector('input[name="edit_pk"]');
      if (isEdit || !urls.nextReportNo || !coaType) return;
      var q = '?coa_type=' + encodeURIComponent(coaType.value) + '&report_dt=' + encodeURIComponent((reportDt && reportDt.value) || '');
      fetch(urls.nextReportNo + q, { credentials: 'same-origin' })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (d.report_no && reportNo) reportNo.value = d.report_no;
        });
    }

    function fetchMetaAndPopulate(params) {
      if (!urls.subjectMeta) return;
      var qs = Object.keys(params).map(function (k) {
        return encodeURIComponent(k) + '=' + encodeURIComponent(params[k] || '');
      }).join('&');
      fetch(urls.subjectMeta + '?' + qs, { credentials: 'same-origin' })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          var m = data.meta || {};
          if (m.cust_id !== undefined) setSelectVal(customerSel, m.cust_id);
          if (m.prod_id !== undefined) setSelectVal(productSel, m.prod_id);
          if (m.item_id !== undefined) setSelectVal(itemSel, m.item_id);
          if (m.supl_id !== undefined) setSelectVal(supplierSel, m.supl_id);
          if (batchLineHidden && m.batch_line_id !== undefined) batchLineHidden.value = m.batch_line_id;
          if (inwardHidden && m.inward_id !== undefined) inwardHidden.value = m.inward_id;
          if (inwardBatchHidden && m.inward_batch_id !== undefined) inwardBatchHidden.value = m.inward_batch_id;
          if (batchNoInp && m.batch_no !== undefined) batchNoInp.value = m.batch_no;
          if (batchSizeInp && m.batch_size !== undefined) batchSizeInp.value = m.batch_size;
          if (qtyRecdInp && m.qty_received !== undefined) qtyRecdInp.value = m.qty_received;
          if (mfgDtInp && m.mfg_dt !== undefined) mfgDtInp.value = m.mfg_dt;
          if (expDtInp && m.exp_dt !== undefined) expDtInp.value = m.exp_dt;
          if (manufacturerInp && m.manufacturer !== undefined) manufacturerInp.value = m.manufacturer;
          if (licenseNoInp && m.license_no !== undefined) licenseNoInp.value = m.license_no;
          if (grnNoInp && m.grn_no !== undefined) grnNoInp.value = m.grn_no;
          if (grnDtInp && m.grn_dt !== undefined) grnDtInp.value = m.grn_dt;
          if (challanNoInp && m.challan_no !== undefined) challanNoInp.value = m.challan_no;
          if (challanDtInp && m.challan_dt !== undefined) challanDtInp.value = m.challan_dt;
          if (receiptDt && m.receipt_dt !== undefined) receiptDt.value = m.receipt_dt;

          if (data.limitations_map && typeof data.limitations_map === 'object') {
            Object.keys(data.limitations_map).forEach(function (k) {
              limitationsMap[k] = data.limitations_map[k];
            });
          }
          if (Array.isArray(data.test_lines) && data.test_lines.length) {
            testRows = data.test_lines;
            renderTests();
          }
          if (Array.isArray(data.assay_lines) && data.assay_lines.length) {
            assayRows = data.assay_lines;
            renderAssays();
          }
        });
    }

    function loadSavedList() {
      if (!urls.listRows || !listBody) return;
      var t = filterType ? filterType.value : '';
      var q = filterSearch ? filterSearch.value : '';
      fetch(urls.listRows + '?coa_type=' + encodeURIComponent(t) + '&q=' + encodeURIComponent(q), { credentials: 'same-origin' })
        .then(function (r) { return r.json(); })
        .then(function (data) {
          var rows = data.rows || [];
          if (listCount) listCount.textContent = '(' + rows.length + ')';
          if (!rows.length) {
            listBody.innerHTML = '<tr><td colspan="9" class="empty-row">No COA records found.</td></tr>';
            return;
          }
          listBody.innerHTML = rows.map(function (r, idx) {
            var badge = r.is_complies
              ? '<span class="coa-badge coa-badge--ok">' + esc(r.opinion) + '</span>'
              : '<span class="coa-badge coa-badge--bad">' + esc(r.opinion) + '</span>';
            return '<tr>' +
              '<td class="col-idx">' + (idx + 1) + '</td>' +
              '<td><strong>' + esc(r.report_no) + '</strong></td>' +
              '<td><span class="coa-badge coa-badge--type">' + esc(r.coa_type) + '</span></td>' +
              '<td>' + esc(r.report_dt) + '</td>' +
              '<td>' + esc(r.subject) + '</td>' +
              '<td>' + esc(r.batch_no) + '</td>' +
              '<td>' + esc(r.party_or_supplier) + '</td>' +
              '<td>' + badge + '</td>' +
              '<td class="col-actions">' +
                '<a href="' + esc(r.print_url) + '" target="_blank" rel="noopener" class="btn-action" title="Print / View COA"><i class="bi bi-printer"></i></a>' +
                '<a href="' + esc(r.edit_url) + '" hx-boost="false" class="btn-action btn-edit" title="Edit"><i class="bi bi-pencil"></i></a>' +
                '<button type="button" class="btn-action btn-delete" title="Delete" data-delete-url="' + esc(r.delete_url) + '" data-delete-name="' + esc(r.report_no) + '" onclick="openDeleteModal(this.dataset.deleteUrl, this.dataset.deleteName)"><i class="bi bi-trash"></i></button>' +
              '</td>' +
            '</tr>';
          }).join('');
        });
    }

    // Hydrate existing JSON grids (edit mode or validation POST recovery)
    try {
      var parsedTests = testLinesJson && testLinesJson.value ? JSON.parse(testLinesJson.value) : [];
      if (Array.isArray(parsedTests)) testRows = parsedTests;
    } catch (e) { testRows = []; }
    try {
      var parsedAssays = assayLinesJson && assayLinesJson.value ? JSON.parse(assayLinesJson.value) : [];
      if (Array.isArray(parsedAssays)) assayRows = parsedAssays;
    } catch (e) { assayRows = []; }

    var addTestBtn = document.getElementById('coaAddTestRow');
    if (addTestBtn) {
      addTestBtn.addEventListener('click', function () {
        testRows.push({ sr_no: testRows.length + 1, test_id: '', test_name: '', result: '', specification: '' });
        renderTests();
      });
    }
    var addAssayBtn = document.getElementById('coaAddAssayRow');
    if (addAssayBtn) {
      addAssayBtn.addEventListener('click', function () {
        assayRows.push({ ingredient_name: '', labeled_amount: '', observed_amount: '', percent_labeled: '', limit: '90.0% to 110.0%' });
        renderAssays();
      });
    }

    document.querySelectorAll('.coa-sym-btn').forEach(function (btn) {
      btn.addEventListener('mousedown', function (e) {
        e.preventDefault();
      });
      btn.addEventListener('click', function () {
        var sym = this.getAttribute('data-sym') || '';
        var target = activeResultInput;
        if (!target || !document.body.contains(target)) {
          var allRes = testBody ? testBody.querySelectorAll('.coa-t-res') : [];
          target = allRes.length ? allRes[allRes.length - 1] : null;
        }
        if (!target) return;
        var start = target.selectionStart != null ? target.selectionStart : target.value.length;
        var end = target.selectionEnd != null ? target.selectionEnd : target.value.length;
        target.value = target.value.slice(0, start) + sym + target.value.slice(end);
        target.focus();
        target.setSelectionRange(start + sym.length, start + sym.length);
        target.dispatchEvent(new Event('input', { bubbles: true }));
      });
    });

    if (coaType) {
      coaType.addEventListener('change', function () {
        applyTypeVisibility();
        refreshNextReportNo();
        if (specRef) {
          if (coaType.value === 'FP') specRef.value = 'AS PER BP / I.H.S SPECIFICATION';
          else if (coaType.value === 'RM') specRef.value = 'AS PER I.P. SPECIFICATION';
          else specRef.value = 'PMS/';
        }
        loadSubjectOptions();
      });
    }

    if (fpBatchLookup) {
      fpBatchLookup.addEventListener('change', function () {
        if (!this.value) return;
        fetchMetaAndPopulate({ coa_type: 'FP', batch_line_id: this.value });
      });
    }
    if (inwBatchLookup) {
      inwBatchLookup.addEventListener('change', function () {
        if (!this.value) return;
        fetchMetaAndPopulate({ coa_type: coaType ? coaType.value : 'RM', inward_batch_id: this.value });
      });
    }
    if (productSel) {
      productSel.addEventListener('change', function () {
        if (coaType && coaType.value === 'FP' && this.value) {
          fetchMetaAndPopulate({ coa_type: 'FP', prod_id: this.value });
        }
      });
    }
    if (itemSel) {
      itemSel.addEventListener('change', function () {
        if (coaType && coaType.value !== 'FP' && this.value) {
          fetchMetaAndPopulate({ coa_type: coaType.value, item_id: this.value });
        }
      });
    }

    if (filterType) filterType.addEventListener('change', loadSavedList);
    if (filterSearch) filterSearch.addEventListener('input', loadSavedList);

    form.addEventListener('submit', function () {
      serializeGrids();
    });

    applyTypeVisibility();
    loadSubjectOptions();
    renderAssays();
    loadSavedList();
  };
})();
