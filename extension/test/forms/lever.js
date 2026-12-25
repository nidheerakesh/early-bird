// The page reads the resume and fills in fields it finds empty, as Lever's does.
document.querySelector("#resume-upload-input").addEventListener("change", (event) => {
  document.querySelector(".filename").textContent = event.target.files[0].name;
  const company = document.querySelector("[name=org]");
  if (!company.value) company.value = "Read from the resume";
});
