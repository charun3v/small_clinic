document.addEventListener("DOMContentLoaded", function () {
  // Mobile sidebar toggle
  const menuBtn = document.getElementById("menuToggle");
  const sidebar = document.getElementById("sidebar");
  if (menuBtn && sidebar) {
    menuBtn.addEventListener("click", function () {
      sidebar.classList.toggle("open");
    });
  }

  // ABHA ID auto-formatting: XX-XXXX-XXXX-XXXX
  document.querySelectorAll('input[data-abha-format="true"]').forEach(function (input) {
    input.addEventListener("input", function () {
      const digits = input.value.replace(/\D/g, "").slice(0, 14);
      let formatted = digits;
      if (digits.length > 2) formatted = digits.slice(0, 2) + "-" + digits.slice(2);
      if (digits.length > 6) formatted = digits.slice(0, 2) + "-" + digits.slice(2, 6) + "-" + digits.slice(6);
      if (digits.length > 10) {
        formatted = digits.slice(0, 2) + "-" + digits.slice(2, 6) + "-" + digits.slice(6, 10) + "-" + digits.slice(10);
      }
      input.value = formatted;
    });
  });

  // Live clinic hours check on appointment booking form
  const dateInput = document.getElementById("id_appointment_date");
  const hoursHint = document.getElementById("clinicHoursHint");
  const timeInput = document.getElementById("id_appointment_time");
  const templateInput = document.getElementById("id_schedule_template");
  const checkDate = function () {
    if (!dateInput || !hoursHint || !hoursHint.dataset.url) return;
    const val = dateInput.value;
    if (!val) {
      hoursHint.innerHTML = "";
      return;
    }
    const tplParam = templateInput && templateInput.value ? "&template=" + encodeURIComponent(templateInput.value) : "";
    fetch(hoursHint.dataset.url + "?date=" + encodeURIComponent(val) + tplParam)
      .then(function (r) { return r.json(); })
      .then(function (data) {
        const tPrefix = data.template_name ? "[" + data.template_name + "] " : "";
        if (data.is_holiday) {
          hoursHint.className = "alert alert-error";
          hoursHint.textContent = "Holiday: " + data.holiday_name + ". Closed.";
          if (timeInput) timeInput.disabled = true;
        } else if (!data.is_open) {
          hoursHint.className = "alert alert-warning";
          hoursHint.textContent = tPrefix + data.day_name + ": Clinic is closed.";
          if (timeInput) timeInput.disabled = true;
        } else {
          const slots = data.shifts.map(function (s) {
            return s.start + "–" + s.end;
          }).join(" | ");
          hoursHint.className = "alert alert-teal";
          hoursHint.textContent = tPrefix + data.day_name + ": " + slots;
          if (timeInput) timeInput.disabled = false;
        }
      })
      .catch(function () {
        hoursHint.innerHTML = "";
      });
  };
  if (dateInput && hoursHint) {
    dateInput.addEventListener("change", checkDate);
    if (templateInput) templateInput.addEventListener("change", checkDate);
    if (dateInput.value) checkDate();
  }

  // Clickable calendar slots -> populate left-quarter booking strip
  const slotButtons = document.querySelectorAll(".cal-slot-free");
  slotButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      slotButtons.forEach(function (b) { b.classList.remove("cal-slot-selected"); });
      btn.classList.add("cal-slot-selected");
      if (dateInput) dateInput.value = btn.dataset.date;
      if (timeInput) {
        timeInput.disabled = false;
        timeInput.value = btn.dataset.time;
      }
      checkDate();
      const nameInput = document.getElementById("id_patient_name");
      if (nameInput) nameInput.focus();
    });
  });

  // Consult time spinner live note
  const consultUnitsInput = document.getElementById("id_consult_units");
  const consultNote = document.getElementById("consultUnitNote");
  if (consultUnitsInput && consultNote) {
    const mins = parseInt(consultNote.dataset.minutes || "10", 10);
    const updateNote = function () {
      const units = Math.max(1, parseInt(consultUnitsInput.value || "1", 10));
      if (units === 1) {
        consultNote.textContent = "1 consult time = " + mins + " mins";
      } else {
        consultNote.textContent = "1 consult time = " + mins + " mins (" + (units * mins) + " mins total)";
      }
    };
    consultUnitsInput.addEventListener("input", updateNote);
    consultUnitsInput.addEventListener("change", updateNote);
    updateNote();
  }

  // Existing patient selector auto-fill on appointment booking form
  const patientSelect = document.getElementById("id_patient");
  if (patientSelect && patientSelect.dataset.lookupUrl) {
    patientSelect.addEventListener("change", function () {
      const pid = patientSelect.value;
      if (!pid) return;
      fetch(patientSelect.dataset.lookupUrl + "?id=" + encodeURIComponent(pid))
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (!data.found) return;
          const setIfExists = function (id, val) {
            const el = document.getElementById(id);
            if (el && val !== undefined && val !== null) el.value = val;
          };
          setIfExists("id_patient_name", data.full_name);
          setIfExists("id_age", data.age);
          setIfExists("id_phone", data.phone);
          setIfExists("id_address", data.address);
        })
        .catch(function () {});
    });
  }

  // Confirm delete dialogs
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.dataset.confirm)) {
        e.preventDefault();
      }
    });
  });

  // Live image preview for file/scan upload inputs
  document.querySelectorAll('input[type="file"][data-preview-target]').forEach(function (input) {
    input.addEventListener("change", function () {
      const target = document.getElementById(input.dataset.previewTarget);
      if (!target) return;
      target.innerHTML = "";
      const file = input.files && input.files[0];
      if (!file) return;
      if (file.type && file.type.startsWith("image/")) {
        const img = document.createElement("img");
        img.src = URL.createObjectURL(file);
        img.style.maxWidth = "260px";
        img.style.maxHeight = "200px";
        img.style.borderRadius = "4px";
        img.style.border = "1px solid #c5cfd9";
        img.style.marginTop = "6px";
        target.appendChild(img);
      } else {
        const info = document.createElement("div");
        info.className = "help-text";
        info.style.marginTop = "4px";
        info.textContent = "Selected file: " + file.name + " (" + Math.round(file.size / 1024) + " KB)";
        target.appendChild(info);
      }
    });
  });
});
