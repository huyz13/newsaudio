class TTSPlayer {
    constructor() {
        this.audio = new Audio();
        this.isPlaying = false;
        this.currentArticleId = null;
    }

    async generateAndPlay(articleId) {
        try {
            // Hiển thị loading
            this.showLoading();

            // Nếu đang phát cùng một bài, toggle play/pause
            if (this.currentArticleId === articleId && this.audio.src) {
                this.togglePlayPause();
                return;
            }

            // Lấy audio từ server
            const response = await fetch(`/generate_audio/${articleId}`);
            const data = await response.json();

            if (!data.success) {
                throw new Error(data.error || 'Failed to generate audio');
            }

            // Cập nhật audio source
            this.audio.src = data.audio_data;
            this.currentArticleId = articleId;

            // Phát audio
            this.play();

        } catch (error) {
            console.error('Error:', error);
            alert('Có lỗi xảy ra khi tạo audio');
        } finally {
            this.hideLoading();
        }
    }

    play() {
        this.audio.play();
        this.isPlaying = true;
        this.updatePlayButton();
    }

    pause() {
        this.audio.pause();
        this.isPlaying = false;
        this.updatePlayButton();
    }

    togglePlayPause() {
        if (this.isPlaying) {
            this.pause();
        } else {
            this.play();
        }
    }

    updatePlayButton() {
        const button = document.querySelector(`#ttsButton`);
        if (button) {
            button.innerHTML = this.isPlaying ? 
                '<i class="fas fa-pause"></i> Tạm dừng' : 
                '<i class="fas fa-play"></i> Nghe bài viết';
        }
    }

    showLoading() {
        const button = document.querySelector('#ttsButton');
        if (button) {
            button.disabled = true;
            button.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang tạo audio...';
        }
    }

    hideLoading() {
        const button = document.querySelector('#ttsButton');
        if (button) {
            button.disabled = false;
            this.updatePlayButton();
        }
    }
}

// Khởi tạo player
const ttsPlayer = new TTSPlayer();

// Thêm event listeners khi audio kết thúc
ttsPlayer.audio.addEventListener('ended', () => {
    ttsPlayer.isPlaying = false;
    ttsPlayer.updatePlayButton();
});
