// Debounce function để giảm số lần gọi API
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

// Xử lý tìm kiếm realtime
class SearchHandler {
    constructor() {
        this.searchInput = document.getElementById('searchInput');
        this.searchResults = document.getElementById('searchResults');
        this.init();
    }

    init() {
        if (this.searchInput) {
            this.searchInput.addEventListener('input', debounce((e) => {
                this.handleSearch(e.target.value);
            }, 300));
        }
    }

    async handleSearch(query) {
        if (!query.trim()) {
            this.clearResults();
            return;
        }

        try {
            const response = await fetch(`/search?q=${encodeURIComponent(query)}`);
            const data = await response.json();

            if (data.success) {
                this.displayResults(data.results);
            }
        } catch (error) {
            console.error('Search error:', error);
        }
    }

    displayResults(results) {
        if (!this.searchResults) return;

        if (results.length === 0) {
            this.searchResults.innerHTML = '<div class="no-results">Không tìm thấy kết quả</div>';
            return;
        }

        const html = results.map(result => `
            <div class="search-result-item">
                <a href="/article/${result.id}">
                    <h3>${result.title}</h3>
                    <p>${result.summary || result.content.substring(0, 150)}...</p>
                </a>
            </div>
        `).join('');

        this.searchResults.innerHTML = html;
        this.searchResults.style.display = 'block';
    }

    clearResults() {
        if (this.searchResults) {
            this.searchResults.innerHTML = '';
            this.searchResults.style.display = 'none';
        }
    }
}

// Khởi tạo search handler khi trang load
document.addEventListener('DOMContentLoaded', () => {
    new SearchHandler();

    // Ẩn kết quả tìm kiếm khi click ra ngoài
    document.addEventListener('click', (e) => {
        const searchResults = document.getElementById('searchResults');
        const searchInput = document.getElementById('searchInput');
        
        if (searchResults && searchInput && 
            !searchResults.contains(e.target) && 
            !searchInput.contains(e.target)) {
            searchResults.style.display = 'none';
        }
    });
});
