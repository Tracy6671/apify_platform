const scrollBtn = document.getElementById('scrollToBottomBtn');
scrollBtn.addEventListener('click', function() {
    document.getElementsByClassName('footer')[0].scrollIntoView({ behavior:'smooth' });
});

const backToHomeBtn = document.getElementById('backToHomeBtn');
backToHomeBtn.addEventListener('click', function() {
    window.location.href = '{{ url_for("api.back_home") }}'
})