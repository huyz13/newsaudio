// Xử lý xóa bài viết
function deleteArticle(articleId) {
    if (confirm('Bạn có chắc chắn muốn xóa bài viết này?')) {
        fetch(`/admin/article/delete/${articleId}`, {
            method: 'POST',
        })
        .then(response => {
            if (response.ok) {
                location.reload();
            } else {
                throw new Error('Failed to delete article');
            }
        })
        .catch(error => {
            console.error('Error:', error);
            alert('Có lỗi xảy ra khi xóa bài viết');
        });
    }
}

// Xử lý toggle comment
function toggleComment(commentId) {
    fetch(`/admin/comment/toggle/${commentId}`, {
        method: 'POST',
    })
    .then(response => {
        if (response.ok) {
            location.reload();
        } else {
            throw new Error('Failed to toggle comment');
        }
    })
    .catch(error => {
        console.error('Error:', error);
        alert('Có lỗi xảy ra khi thay đổi trạng thái bình luận');
    });
}

// Xử lý upload ảnh trong editor
function initImageUpload() {
    const imageInput = document.getElementById('imageInput');
    if (imageInput) {
        imageInput.addEventListener('change', async function() {
            const formData = new FormData();
            formData.append('image', this.files[0]);

            try {
                const response = await fetch('/admin/upload-image', {
                    method: 'POST',
                    body: formData
                });
                
                const data = await response.json();
                if (data.success) {
                    const imageUrl = data.url;
                    // Chèn URL ảnh vào editor
                    insertImageToEditor(imageUrl);
                }
            } catch (error) {
                console.error('Error:', error);
                alert('Có lỗi xảy ra khi upload ảnh');
            }
        });
    }
}

// Khởi tạo các chức năng admin khi trang load
document.addEventListener('DOMContentLoaded', function() {
    // Init image upload
    initImageUpload();

    // Init rich text editor nếu có
    const editor = document.getElementById('content');
    if (editor) {
        ClassicEditor
            .create(editor)
            .catch(error => {
                console.error(error);
            });
    }
});
