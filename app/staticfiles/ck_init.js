window.addEventListener("load", function() {
    var st = document.createElement("style");
    st.innerHTML = ".ck-editor__editable_inline { min-height: 300px; resize: vertical; overflow: auto; }";
    document.head.appendChild(st);

    var ta = document.getElementById("id_content");
    if (ta && window.ClassicEditor) {
        ClassicEditor.create(ta, { language: 'ru' }).catch(function(e) { console.error(e); });
    }
});
