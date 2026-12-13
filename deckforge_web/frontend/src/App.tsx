import { BrowserRouter, Routes, Route } from 'react-router-dom'
import DeckListView from './components/DeckListView'
import DeckEditorView from './components/DeckEditorView'
import WishlistView from './components/WishlistView'
import './App.css'

export default function App() {
  return (
    <BrowserRouter>
      <div className="app">
        <Routes>
          <Route path="/" element={<DeckListView />} />
          <Route path="/decks/:name" element={<DeckEditorView />} />
          <Route path="/friends/:friend" element={<WishlistView />} />
        </Routes>
      </div>
    </BrowserRouter>
  )
}
