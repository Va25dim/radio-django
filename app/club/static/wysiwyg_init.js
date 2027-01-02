window.addEventListener("load", function() {
    var jq = window.django ? window.django.jQuery : window.jQuery;
    var ta = document.getElementById("id_content");
    if (!ta || !jq) return;

    var link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = "https://cdnjs.cloudflare.com/ajax/libs/summernote/0.8.20/summernote-lite.min.css";
    document.head.appendChild(link);

    jq.getScript("https://cdnjs.cloudflare.com/ajax/libs/summernote/0.8.20/summernote-lite.min.js", function() {
        jq.getScript("https://cdnjs.cloudflare.com/ajax/libs/summernote/0.8.20/lang/summernote-ru-RU.min.js", function() {
            jq(ta).summernote({
                lang: 'ru-RU',
                height: 360,
                toolbar: [
                    ['style', ['style']],
                    ['font', ['bold', 'italic', 'underline', 'clear']],
                    ['color', ['color']],
                    ['para', ['ul', 'ol', 'paragraph']],
                    ['table', ['table']],
                    ['insert', ['link', 'picture', 'video']],
                    ['view', ['codeview', 'fullscreen']]
                ]
            });
        });
    });
});
