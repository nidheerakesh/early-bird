/**
 * A made-up application form in the shape of a newer Greenhouse page: a React app with controlled
 * inputs, lists drawn by react-select, and a file input that is emptied once the file is taken.
 */
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import Select from "react-select";

window.submits = 0;
window.formState = {};

function Text({ id, label, required, type = "text", area = false, ...rest }) {
  const [value, setValue] = useState("");
  const Tag = area ? "textarea" : "input";
  return (
    <div className="field-wrapper">
      <div className="text-input-wrapper">
        <label id={`${id}-label`} htmlFor={id} className="label">
          {label}
          {required && <span aria-hidden="true">*</span>}
        </label>
        <Tag
          id={id}
          className="input"
          aria-required={!!required}
          {...(area ? {} : { type })}
          {...rest}
          value={value}
          onChange={(event) => {
            window.formState[id] = event.target.value;
            setValue(event.target.value);
          }}
        />
      </div>
    </div>
  );
}

function List({ id, label, required, options }) {
  const [value, setValue] = useState(null);
  return (
    <div className="field-wrapper">
      <div className="select">
        <div className="select__container">
          <label id={`${id}-label`} htmlFor={id} className="label select__label">
            {label}
            {required && <span aria-hidden="true">*</span>}
          </label>
          <Select
            inputId={id}
            aria-labelledby={`${id}-label`}
            classNamePrefix="select"
            className="select-shell"
            placeholder="Select..."
            required={required}
            options={options.map((option) => ({ label: option, value: option }))}
            value={value}
            onChange={(next) => {
              window.formState[id] = next.value;
              setValue(next);
            }}
          />
        </div>
      </div>
    </div>
  );
}

function Upload({ id, label, required }) {
  const [name, setName] = useState("");
  return (
    <div className="file-upload" role="group" aria-labelledby={`upload-label-${id}`}>
      <div id={`upload-label-${id}`} className="label upload-label">
        {label}
        {required && <span>*</span>}
      </div>
      {name ? (
        <p className="file-upload__filename">{name}</p>
      ) : (
        <div className="button-container">
          <button type="button">Attach</button>
          <label className="visually-hidden" htmlFor={id}>
            Attach
          </label>
          <input
            id={id}
            className="visually-hidden"
            type="file"
            accept=".pdf,.doc,.docx,.txt,.rtf"
            onChange={(event) => {
              const file = event.target.files[0];
              window.formState[id] = { name: file.name, size: file.size, type: file.type };
              setName(file.name);
            }}
          />
        </div>
      )}
    </div>
  );
}

function App() {
  return (
    <form
      id="application-form"
      onSubmit={(event) => {
        event.preventDefault();
        window.submits++;
      }}
    >
      <Text id="first_name" label="First Name" required autoComplete="given-name" />
      <Text id="last_name" label="Last Name" required autoComplete="family-name" />
      <Text id="preferred_name" label="Preferred First Name" />
      <Text id="email" label="Email" required autoComplete="email" />
      <fieldset className="phone-input">
        <List id="country" label="Country" options={["Iceland+354", "India+91", "Indonesia+62"]} />
        <Text id="phone" label="Phone" type="tel" required autoComplete="tel" />
      </fieldset>
      <List id="candidate-location" label="Location (City)" required options={[]} />
      <Upload id="resume" label="Resume/CV" required />
      <Upload id="cover_letter" label="Cover Letter" />
      <Text id="question_101" label="LinkedIn Profile" />
      <Text id="question_102" label="GitHub or portfolio link" />
      <List
        id="question_103"
        label="Are you legally authorized to work in India?"
        required
        options={["Yes", "No"]}
      />
      <Text id="question_104" label="Why do you want to work at Tern Labs?" required area />
      <Text id="question_105" label="How did you hear about this role?" required />
      <div className="trap">
        <Text id="question_199" label="Email" />
      </div>
      <div className="eeoc__container">
        <h3>Voluntary Self-Identification</h3>
        <List id="gender" label="Gender" options={["Male", "Female", "Decline To Self Identify"]} />
      </div>
      <Text id="question_106" label="Type your full name as a signature" required />
      <button type="submit" className="btn">
        Submit application
      </button>
    </form>
  );
}

flushSync(() => createRoot(document.getElementById("root")).render(<App />));
