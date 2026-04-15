const intakeForm = document.getElementById("intakeForm");
const followupForm = document.getElementById("followupForm");
const narrativeInput = document.getElementById("narrative");
const continueBtn = document.getElementById("continueBtn");
const questionSection = document.getElementById("questionSection");
const resultsContainer = document.getElementById("results");
const summaryCard = document.getElementById("summaryCard");
const statusLine = document.getElementById("statusLine");
const profileChips = document.getElementById("profileChips");
const schemeCount = document.getElementById("schemeCount");
const resultTemplate = document.getElementById("resultTemplate");
const voiceBtn = document.getElementById("voiceBtn");

const UI = {
  en: {
    statusConnected: (model) => `Groq is connected with ${model}.`,
    statusFallback: "Groq key not found, so the app will use local extraction rules.",
    statusAnalyze: "Reading your paragraph and checking scheme eligibility...",
    statusUpdate: "Updating your profile and ranking the schemes...",
    statusDone: (model, enabled) => enabled ? `Analysis completed with ${model}.` : "Analysis completed with local extraction rules.",
    statusEmpty: "Please enter your paragraph first.",
    statusMetaError: "Could not load app metadata.",
    statusVoiceUnsupported: "Voice input is not supported in this browser.",
    statusVoiceListening: "Listening... speak your details now.",
    statusVoiceDone: "Voice input captured. You can review and submit it.",
    statusVoiceError: "Could not capture voice input.",
    recommendations: "Recommendations",
    missingOption: (label) => `Select ${label}`,
    noResults: "No exact scheme match found yet. Try refining the profile details and run again.",
    whyMatch: "Why this matches",
    verify: "Things to verify",
    applyMode: "Apply Mode",
    documents: "Documents",
    applyLink: "Apply Link",
    officialWebsite: "Official Website",
    profileLabels: {
      name: "Name",
      age: "Age",
      gender: "Gender",
      state: "State",
      category: "Category",
      annual_income: "Income",
      occupation: "Occupation",
      land_owner: "Land Owner",
    },
    yes: "Yes",
    no: "No",
  },
  hi: {
    statusConnected: (model) => `Groq ${model} के साथ जुड़ा हुआ है।`,
    statusFallback: "Groq key नहीं मिला, इसलिए ऐप स्थानीय extraction rules का उपयोग करेगा।",
    statusAnalyze: "आपकी जानकारी पढ़कर योजनाओं का मिलान किया जा रहा है...",
    statusUpdate: "आपकी प्रोफाइल अपडेट करके योजनाएं रैंक की जा रही हैं...",
    statusDone: (model, enabled) => enabled ? `${model} के साथ विश्लेषण पूरा हुआ।` : "स्थानीय extraction rules के साथ विश्लेषण पूरा हुआ।",
    statusEmpty: "पहले अपना विवरण लिखें।",
    statusMetaError: "ऐप metadata लोड नहीं हो सका।",
    statusVoiceUnsupported: "इस ब्राउज़र में voice input उपलब्ध नहीं है।",
    statusVoiceListening: "सुन रहा है... अब अपनी जानकारी बोलें।",
    statusVoiceDone: "Voice input मिल गया। चाहें तो देखकर submit करें।",
    statusVoiceError: "Voice input कैप्चर नहीं हो सका।",
    recommendations: "सिफारिशें",
    missingOption: (label) => `${label} चुनें`,
    noResults: "अभी कोई सटीक योजना मैच नहीं मिला। कृपया प्रोफाइल की जानकारी और बेहतर करें।",
    whyMatch: "यह योजना क्यों मेल खाती है",
    verify: "इन बातों की पुष्टि करें",
    applyMode: "आवेदन माध्यम",
    documents: "दस्तावेज",
    applyLink: "आवेदन लिंक",
    officialWebsite: "आधिकारिक वेबसाइट",
    profileLabels: {
      name: "नाम",
      age: "उम्र",
      gender: "लिंग",
      state: "राज्य",
      category: "श्रेणी",
      annual_income: "आय",
      occupation: "पेशा",
      land_owner: "भूमि स्वामी",
    },
    yes: "हाँ",
    no: "नहीं",
  },
};

let extractedProfile = {};
let pendingNarrative = "";
let currentLanguage = "en";
let metaCache = {};

function detectLanguage(text) {
  return /[\u0900-\u097F]/.test(text || "") ? "hi" : "en";
}

function t() {
  return UI[currentLanguage] || UI.en;
}

function setStaticLanguage(language) {
  currentLanguage = language;
  document.documentElement.lang = language === "hi" ? "hi" : "en";
  document.title = language === "hi" ? "योजना AI" : "Yojana AI";
  const heading = document.querySelector(".result-panel .panel-heading h2");
  if (heading) {
    heading.textContent = t().recommendations;
  }
}

async function fetchMeta() {
  const response = await fetch("/api/meta");
  metaCache = await response.json();
  schemeCount.textContent = String(metaCache.scheme_count || 43);
  statusLine.textContent = metaCache.groq_enabled
    ? t().statusConnected(metaCache.groq_model)
    : t().statusFallback;
}

function renderProfile(profile) {
  profileChips.innerHTML = "";
  const labels = t().profileLabels;
  const pairs = [
    [labels.name, profile.name],
    [labels.age, profile.age],
    [labels.gender, profile.gender],
    [labels.state, profile.state],
    [labels.category, profile.category],
    [labels.annual_income, profile.annual_income ? `₹${Number(profile.annual_income).toLocaleString("en-IN")}` : null],
    [labels.occupation, profile.occupation],
    [labels.land_owner, profile.land_owner === null || profile.land_owner === undefined ? null : (profile.land_owner ? t().yes : t().no)],
  ];

  pairs.forEach(([label, value]) => {
    if (!value && value !== 0) {
      return;
    }
    const chip = document.createElement("div");
    chip.className = "chip";
    chip.textContent = `${label}: ${value}`;
    profileChips.appendChild(chip);
  });
}

function renderQuestions(questions) {
  followupForm.innerHTML = "";
  if (!questions.length) {
    questionSection.classList.add("hidden");
    return;
  }

  questions.forEach((question) => {
    const wrapper = document.createElement("div");
    wrapper.className = "question-field";

    const label = document.createElement("label");
    label.setAttribute("for", question.field);
    label.textContent = question.label;
    wrapper.appendChild(label);

    let control;
    if (question.type === "select") {
      control = document.createElement("select");
      const emptyOption = document.createElement("option");
      emptyOption.value = "";
      emptyOption.textContent = t().missingOption(question.label);
      control.appendChild(emptyOption);
      question.options.forEach((option) => {
        const optionElement = document.createElement("option");
        if (typeof option === "object") {
          optionElement.value = option.value;
          optionElement.textContent = option.label;
        } else {
          optionElement.value = option;
          optionElement.textContent = option;
        }
        control.appendChild(optionElement);
      });
    } else {
      control = document.createElement("input");
      control.type = question.type;
      control.placeholder = question.placeholder || "";
    }

    control.id = question.field;
    control.name = question.field;
    wrapper.appendChild(control);
    followupForm.appendChild(wrapper);
  });

  questionSection.classList.remove("hidden");
}

function renderResults(payload) {
  summaryCard.classList.remove("hidden");
  summaryCard.textContent = payload.summary;
  resultsContainer.innerHTML = "";

  if (!payload.results.length) {
    const emptyState = document.createElement("div");
    emptyState.className = "scheme-card";
    emptyState.textContent = t().noResults;
    resultsContainer.appendChild(emptyState);
    return;
  }

  payload.results.forEach((scheme) => {
    const fragment = resultTemplate.content.cloneNode(true);
    fragment.querySelector(".scheme-type").textContent = scheme.scheme_type || "Scheme";
    fragment.querySelector(".scheme-name").textContent = scheme.scheme_name;
    fragment.querySelector(".score-badge").textContent = `${scheme.score} pts`;
    fragment.querySelector(".scheme-description").textContent = scheme.description || "No description available.";
    fragment.querySelector(".benefit-box").textContent =
      scheme.financial_benefit || scheme.non_financial_benefit || "Benefit details not available.";
    fragment.querySelector(".mini-section strong").textContent = t().whyMatch;

    const reasonList = fragment.querySelector(".reason-list");
    (scheme.reasons || []).forEach((reason) => {
      const item = document.createElement("li");
      item.textContent = reason;
      reasonList.appendChild(item);
    });

    const cautionWrap = fragment.querySelector(".caution-wrap");
    const cautionHeading = cautionWrap.querySelector("strong");
    const cautionList = fragment.querySelector(".caution-list");
    cautionHeading.textContent = t().verify;
    if (scheme.cautions && scheme.cautions.length) {
      cautionWrap.classList.remove("hidden");
      scheme.cautions.forEach((caution) => {
        const item = document.createElement("li");
        item.textContent = caution;
        cautionList.appendChild(item);
      });
    }

    const labels = fragment.querySelectorAll(".meta-label");
    labels[0].textContent = t().applyMode;
    labels[1].textContent = t().documents;
    fragment.querySelector(".apply-mode").textContent = scheme.apply_mode || "Not specified";
    fragment.querySelector(".documents").textContent = (scheme.documents_required || []).join(", ") || "Not specified";

    const linksRow = fragment.querySelector(".links-row");
    if (scheme.apply_link) {
      const applyLink = document.createElement("a");
      applyLink.className = "link-pill";
      applyLink.href = scheme.apply_link;
      applyLink.target = "_blank";
      applyLink.rel = "noreferrer";
      applyLink.textContent = t().applyLink;
      linksRow.appendChild(applyLink);
    }

    if (scheme.official_website) {
      const siteLink = document.createElement("a");
      siteLink.className = "link-pill";
      siteLink.href = scheme.official_website;
      siteLink.target = "_blank";
      siteLink.rel = "noreferrer";
      siteLink.textContent = t().officialWebsite;
      linksRow.appendChild(siteLink);
    }

    resultsContainer.appendChild(fragment);
  });
}

async function processProfile(answers = {}) {
  const response = await fetch("/api/process", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      narrative: pendingNarrative,
      answers,
    }),
  });

  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || "Something went wrong");
  }

  setStaticLanguage(payload.language || detectLanguage(pendingNarrative));
  extractedProfile = payload.profile || {};
  renderProfile(extractedProfile);

  if (payload.status === "needs_more_info") {
    statusLine.textContent = payload.message;
    summaryCard.classList.add("hidden");
    resultsContainer.innerHTML = "";
    renderQuestions(payload.questions || []);
    return;
  }

  questionSection.classList.add("hidden");
  statusLine.textContent = t().statusDone(payload.groq_model, payload.groq_enabled);
  renderResults(payload);
}

function setupVoiceInput() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    voiceBtn.addEventListener("click", () => {
      statusLine.textContent = t().statusVoiceUnsupported;
    });
    return;
  }

  const recognition = new SpeechRecognition();
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;

  voiceBtn.addEventListener("click", () => {
    currentLanguage = detectLanguage(narrativeInput.value);
    recognition.lang = currentLanguage === "hi" ? "hi-IN" : "en-IN";
    statusLine.textContent = t().statusVoiceListening;
    recognition.start();
  });

  recognition.addEventListener("result", (event) => {
    const transcript = event.results[0][0].transcript || "";
    narrativeInput.value = narrativeInput.value ? `${narrativeInput.value} ${transcript}` : transcript;
    pendingNarrative = narrativeInput.value.trim();
    setStaticLanguage(detectLanguage(pendingNarrative));
    statusLine.textContent = t().statusVoiceDone;
  });

  recognition.addEventListener("error", () => {
    statusLine.textContent = t().statusVoiceError;
  });
}

intakeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  pendingNarrative = narrativeInput.value.trim();
  setStaticLanguage(detectLanguage(pendingNarrative));
  if (!pendingNarrative) {
    statusLine.textContent = t().statusEmpty;
    return;
  }

  statusLine.textContent = t().statusAnalyze;
  try {
    await processProfile();
  } catch (error) {
    statusLine.textContent = error.message;
  }
});

continueBtn.addEventListener("click", async () => {
  const formData = new FormData(followupForm);
  const answers = Object.fromEntries(formData.entries());
  statusLine.textContent = t().statusUpdate;
  try {
    await processProfile(answers);
  } catch (error) {
    statusLine.textContent = error.message;
  }
});

fetchMeta()
  .then(() => {
    setStaticLanguage("en");
    setupVoiceInput();
  })
  .catch(() => {
    statusLine.textContent = t().statusMetaError;
    setupVoiceInput();
  });
