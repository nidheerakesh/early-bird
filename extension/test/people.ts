import type { Profile, Resume } from "../src/shared/types";

/** Made up. */
export const PROFILE: Profile = {
  contact: {
    first_name: "Asha",
    last_name: "Varma",
    phone: "+91 90000 00001",
    email: "",
    city: "Kottayam",
    state: "Kerala",
    country: "India",
  },
  batch_year: 2027,
  branch: "Computer Science",
  semester: 6,
  cpi: 8.4,
  education: [
    { institution: "Example Institute of Technology", degree: "B.Tech", field: "Computer Science", start_year: 2023, end_year: 2027, score: "8.4" },
    { institution: "Example School", degree: "Class XII", field: "Science", start_year: 2021, end_year: 2023, score: "94%" },
  ],
  skills: ["Python", "SQL"],
  links: { linkedin: "linkedin.example/in/asha", github: "https://github.example/asha", portfolio: "", other: "" },
  answers: [
    { question: "Are you legally authorized to work in India?", answer: "Yes" },
    { question: "Will you be able to relocate to Kochi?", answer: "yes" },
    { question: "Which languages do you know?", answer: "Python, Rust" },
    { question: "Describe a project you are proud of", answer: "A bus timetable app.\nIt has 40 users." },
    { question: "Why do you want to work at Globex?", answer: "I like Globex." },
    { question: "In a few words, why data?", answer: "Because numbers settle arguments." },
    { question: "Gender", answer: "Saved by mistake" },
    { question: "Can you join in person?", answer: "Yes" },
  ],
};

export const EMAIL = "asha@college.example";

export const RESUMES: Resume[] = [
  { id: "7b0c1c52-6a3f-4b9b-9a55-000000000001", label: "General", filename: "asha-varma.pdf", content_type: "application/pdf", size: 60, is_default: true },
  { id: "7b0c1c52-6a3f-4b9b-9a55-000000000002", label: "ML resume", filename: "asha-varma-ml.pdf", content_type: "application/pdf", size: 60, is_default: false },
];
