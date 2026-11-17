const uploadForm = document.querySelector(".document-form");

if (uploadForm) {
    const uploadButton = uploadForm.querySelector('button[type="submit"]');

    uploadForm.addEventListener("submit", (event) => {
        if (uploadButton.disabled) {
            event.preventDefault();
            return;
        }
        uploadButton.disabled = true;
        uploadButton.textContent = "Indexing PDF…";
    });

    window.addEventListener("pageshow", () => {
        uploadButton.disabled = false;
        uploadButton.textContent = "Upload";
    });
}
